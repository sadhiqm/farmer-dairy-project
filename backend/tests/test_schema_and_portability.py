"""Stored schema + --checkdbschema, migrations on any database, and moving data between databases."""
import json
import os
import sys
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
from sqlalchemy import inspect, text

from app.database import Base, engine as app_engine, make_engine
from app import models  # noqa: F401
from app.schema_check import capture_schema, check_models, diff_schemas, load_snapshot, run_schema_check, save_snapshot
from app.data_portability import PortabilityError, export_data, import_data, row_counts, transfer
from app.migrate import run_migrations


def fresh_sqlite(tmp_path, name=None):
    path = tmp_path / f"{name or uuid.uuid4().hex}.db"
    return make_engine(f"sqlite:///{path.as_posix()}")


def quiet(*_args, **_kwargs):
    pass


# ----------------------------------------------------------------------------- schema snapshot

def test_snapshot_round_trip_has_no_differences(tmp_path):
    manifest = save_snapshot(app_engine, tmp_path / "schema")
    stored = load_snapshot(tmp_path / "schema")
    assert manifest["table_count"] == len(stored["tables"]) >= 17
    assert diff_schemas(stored, capture_schema(app_engine)) == []
    files = {p.name for p in (tmp_path / "schema").iterdir()}
    assert {"manifest.json", "schema.sql", "tables"} <= files
    assert "CREATE TABLE milk_collections" in (tmp_path / "schema" / "schema.sql").read_text(encoding="utf-8")
    payment = json.loads((tmp_path / "schema" / "tables" / "payment_settlements.json").read_text(encoding="utf-8"))
    assert {"status", "status_note", "approved_amount"} <= set(payment["columns"])
    # the manifest records which database it came from, but never its password
    assert "***" in manifest["database"] or manifest["database"].startswith("sqlite")


def test_every_kind_of_change_is_reported(tmp_path):
    eng = fresh_sqlite(tmp_path)
    Base.metadata.create_all(eng)
    save_snapshot(eng, tmp_path / "schema")
    with eng.begin() as conn:
        conn.execute(text("ALTER TABLE farmers ADD COLUMN whatsapp_number VARCHAR(15)"))
        conn.execute(text("CREATE TABLE feed_orders (id INTEGER PRIMARY KEY, kg FLOAT NOT NULL)"))
        conn.execute(text("CREATE INDEX ix_farmers_phone_test ON farmers (phone)"))
        conn.execute(text("DROP TABLE cattle_requests"))
    changes = diff_schemas(load_snapshot(tmp_path / "schema"), capture_schema(eng))
    joined = "\n".join(changes)
    assert "+ table feed_orders (2 columns)" in joined
    assert "- table cattle_requests" in joined
    assert "~ farmers: + column whatsapp_number VARCHAR(15) NULL" in joined
    assert "~ farmers: + index ix_farmers_phone_test ['phone']" in joined


def test_type_and_nullability_changes_are_reported():
    stored = {"tables": {"t": {"columns": {"a": {"type": "FLOAT", "nullable": True, "default": None}},
                               "primary_key": [], "foreign_keys": [], "indexes": {}, "unique_constraints": []}}}
    live = json.loads(json.dumps(stored))
    live["tables"]["t"]["columns"]["a"] = {"type": "NUMERIC(12, 2)", "nullable": False, "default": None}
    changes = diff_schemas(stored, live)
    assert "~ t.a: type 'FLOAT' -> 'NUMERIC(12, 2)'" in changes
    assert "~ t.a: nullable True -> False" in changes


def test_model_check_finds_what_the_app_needs(tmp_path):
    eng = fresh_sqlite(tmp_path)
    Base.metadata.create_all(eng)
    assert check_models(eng) == ([], [])
    with eng.begin() as conn:
        conn.execute(text("ALTER TABLE payment_settlements DROP COLUMN status_note"))
        conn.execute(text("DROP TABLE settlement_status_history"))
    errors, _ = check_models(eng)
    assert "missing table settlement_status_history" in errors
    assert "payment_settlements: missing column(s) status_note" in errors
    # migrate repairs what is missing without touching existing data
    run_migrations(eng)
    assert check_models(eng)[0] == []


def _answers(*replies):
    it = iter(replies)

    def fake_input(_prompt):
        try:
            return next(it)
        except StopIteration:
            raise EOFError
    return fake_input


def test_checkdbschema_prompt_overwrites_only_when_confirmed(tmp_path):
    eng = fresh_sqlite(tmp_path)
    Base.metadata.create_all(eng)
    schema_dir = tmp_path / "schema"
    lines = []

    # First start: nothing stored yet -> offered (default yes, even without a terminal)
    assert run_schema_check(eng, schema_dir, input_fn=_answers(), out=lines.append) is True
    assert load_snapshot(schema_dir) is not None

    with eng.begin() as conn:
        conn.execute(text("ALTER TABLE farmers ADD COLUMN gst_number VARCHAR(20)"))

    lines.clear()  # answer "n": stored schema kept, server still starts
    assert run_schema_check(eng, schema_dir, input_fn=_answers("n"), out=lines.append) is True
    assert any("+ column gst_number" in line for line in lines)
    assert "gst_number" not in load_snapshot(schema_dir)["tables"]["farmers"]["columns"]

    # no terminal attached (service / CI): safe default = do not overwrite
    assert run_schema_check(eng, schema_dir, input_fn=_answers(), out=quiet) is True
    assert "gst_number" not in load_snapshot(schema_dir)["tables"]["farmers"]["columns"]

    lines.clear()  # answer "y": stored schema overwritten, next check is clean
    assert run_schema_check(eng, schema_dir, input_fn=_answers("y"), out=lines.append) is True
    assert "gst_number" in load_snapshot(schema_dir)["tables"]["farmers"]["columns"]
    lines.clear()
    run_schema_check(eng, schema_dir, input_fn=_answers(), out=lines.append)
    assert any("no changes" in line for line in lines)


def test_missing_app_columns_ask_before_starting(tmp_path):
    eng = fresh_sqlite(tmp_path)
    Base.metadata.create_all(eng)
    save_snapshot(eng, tmp_path / "schema")
    with eng.begin() as conn:
        conn.execute(text("DROP TABLE settlement_status_history"))
    lines = []
    # answers: keep stored schema ("n"), then do NOT start the server ("n")
    assert run_schema_check(eng, tmp_path / "schema", input_fn=_answers("n", "n"), out=lines.append) is False
    assert any("missing table settlement_status_history" in line for line in lines)
    assert any("python -m app migrate" in line for line in lines)


def test_cli_flag_runs_the_check_then_starts_uvicorn(tmp_path, monkeypatch):
    import uvicorn
    from app import __main__ as cli
    started = {}
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: started.update(app=a[0], **k))
    code = cli.main(["--checkdbschema", "--yes", "--schema-dir", str(tmp_path / "schema"), "--port", "8123"])
    assert code == 0 and started["app"] == "app.main:app" and started["port"] == 8123
    assert load_snapshot(tmp_path / "schema") is not None
    # `schema check` exits 0 when the database matches, 1 when it differs
    assert cli.main(["schema", "check", "--schema-dir", str(tmp_path / "schema")]) == 0
    assert cli.main(["schema", "check", "--schema-dir", str(tmp_path / "nothing-here")]) == 1


def test_checkdb_reports_health_and_failures(tmp_path, capsys):
    from app import __main__ as cli
    save_snapshot(app_engine, tmp_path / "schema")
    assert cli.main(["checkdb", "--schema-dir", str(tmp_path / "schema")]) == 0
    out = capsys.readouterr().out
    assert "Connection    : OK" in out and "Application   : OK" in out and "Stored schema : matches" in out
    # unreachable / unusable database: exit code 1 with a hint, password never printed
    bad = f"sqlite:///{(tmp_path / 'no-such-folder' / 'x.db').as_posix()}"
    assert cli.main(["checkdb", "--database-url", bad]) == 1
    out = capsys.readouterr().out
    assert "Connection    : FAILED" in out and "Likely cause" in out
    eng = fresh_sqlite(tmp_path)
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE farmers (id INTEGER PRIMARY KEY)"))
    assert cli.main(["checkdb", "--database-url", str(eng.url), "--schema-dir", str(tmp_path / "schema")]) == 1
    assert "PROBLEM - run: python -m app migrate" in capsys.readouterr().out


# ----------------------------------------------------------------------------- data portability

def test_transfer_copies_everything_and_refuses_to_overwrite(tmp_path):
    source_counts = row_counts(app_engine)
    assert source_counts["farmers"] >= 5 and source_counts["milk_collections"] > 0
    target = fresh_sqlite(tmp_path, "target")
    copied = transfer(app_engine, target, out=quiet)
    assert copied == {k: v for k, v in source_counts.items() if k in copied}
    assert row_counts(target) == {k: source_counts[k] for k in row_counts(target)}
    # data really usable: same farmer UIDs, same money totals
    with app_engine.connect() as a, target.connect() as b:
        q = "SELECT farmer_uid FROM farmers ORDER BY id"
        assert a.execute(text(q)).fetchall() == b.execute(text(q)).fetchall()
        q = "SELECT ROUND(SUM(total_amount), 2) FROM milk_collections"
        assert a.execute(text(q)).scalar() == b.execute(text(q)).scalar()
    with pytest.raises(PortabilityError, match="already has data"):
        transfer(app_engine, target, out=quiet)
    transfer(app_engine, target, replace=True, out=quiet)  # explicit replace works
    assert row_counts(target)["farmers"] == source_counts["farmers"]
    with pytest.raises(PortabilityError, match="same database"):
        transfer(app_engine, app_engine, out=quiet)


def test_export_import_round_trip_with_tamper_detection(tmp_path):
    folder = tmp_path / "export"
    manifest = export_data(app_engine, folder, out=quiet)
    assert (folder / "schema" / "manifest.json").exists() and (folder / "data" / "farmers.jsonl").exists()
    target = fresh_sqlite(tmp_path, "imported")
    imported = import_data(target, folder, out=quiet)
    assert imported == {k: v["rows"] for k, v in manifest["tables"].items()}
    with app_engine.connect() as a, target.connect() as b:
        q = "SELECT collection_date, session, quantity_litres, total_amount FROM milk_collections ORDER BY id"
        assert a.execute(text(q)).fetchall() == b.execute(text(q)).fetchall()
    # a modified data file is rejected before anything is written
    f = folder / "data" / "farmers.jsonl"
    f.write_text(f.read_text(encoding="utf-8").replace("Hosahalli", "Hacked", 1), encoding="utf-8")
    with pytest.raises(PortabilityError, match="checksum"):
        import_data(fresh_sqlite(tmp_path, "tampered"), folder, out=quiet)


@pytest.mark.skipif(not os.environ.get("TEST_POSTGRES_URL"), reason="set TEST_POSTGRES_URL to an EMPTY PostgreSQL database")
def test_transfer_to_postgresql_and_keep_working():
    pg = make_engine(os.environ["TEST_POSTGRES_URL"])
    run_migrations(pg)
    transfer(app_engine, pg, replace=True, out=quiet)
    assert row_counts(pg)["milk_collections"] == row_counts(app_engine)["milk_collections"]
    # id sequences were reset: inserting a new row must not collide with copied ids
    with pg.begin() as conn:
        coop_id = conn.execute(text("SELECT id FROM cooperatives LIMIT 1")).scalar()
        new_id = conn.execute(text(
            "INSERT INTO farmers (cooperative_id, farmer_uid, full_name, phone, village, is_active) "
            "VALUES (:c, :u, 'PG Seq Test', '9000000000', 'X', true) RETURNING id"), {"c": coop_id, "u": f"PG-{uuid.uuid4().hex[:6]}"}).scalar()
        assert new_id > conn.execute(text("SELECT MAX(id) FROM farmers WHERE full_name <> 'PG Seq Test'")).scalar()
    assert inspect(pg).has_table("settlement_status_history")
