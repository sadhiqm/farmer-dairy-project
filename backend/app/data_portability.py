"""Move DairySathi data between databases and machines.

* ``transfer``  : copy every table straight from one database to another (any mix of SQLite,
                  PostgreSQL, MySQL; local or across the LAN, e.g. laptop -> server).
* ``export_data``: write the schema snapshot + all rows to a folder (portable, no network needed).
* ``import_data``: load such a folder into another database.

Rules: the target schema is created from the application models; the target must be empty unless
``replace=True`` (which deletes the target's rows first - never drops tables); tables are copied in
foreign-key order; PostgreSQL id sequences are reset afterwards; row counts are verified at the end.
"""
from __future__ import annotations

import datetime
import decimal
import hashlib
import json
from pathlib import Path
from typing import Callable, Dict, List, Optional

from sqlalchemy import func, inspect, insert, select, text, delete
from sqlalchemy.engine import Engine

from app.database import Base
from app import models  # noqa: F401  (registers every table on Base.metadata)
from app.schema_check import save_snapshot

BATCH = 500


class PortabilityError(RuntimeError):
    pass


def _tables():
    return list(Base.metadata.sorted_tables)  # parents before children


def ensure_schema(engine: Engine) -> None:
    """Create any missing tables on the target from the application models."""
    Base.metadata.create_all(bind=engine)


def row_counts(engine: Engine) -> Dict[str, int]:
    existing = set(inspect(engine).get_table_names())
    counts = {}
    with engine.connect() as conn:
        for t in _tables():
            if t.name in existing:
                counts[t.name] = conn.execute(select(func.count()).select_from(t)).scalar_one()
    return counts


def _prepare_target(engine: Engine, replace: bool, out: Callable[[str], None]) -> None:
    ensure_schema(engine)
    non_empty = {k: v for k, v in row_counts(engine).items() if v}
    if non_empty and not replace:
        raise PortabilityError(
            "The target database already has data in: "
            + ", ".join(f"{k} ({v})" for k, v in sorted(non_empty.items()))
            + ". Use --replace to delete the target's rows first."
        )
    if non_empty:
        out(f"  replacing existing target data in {len(non_empty)} tables")
        with engine.begin() as conn:
            for t in reversed(_tables()):
                conn.execute(delete(t))


def _reset_sequences(engine: Engine) -> None:
    if engine.dialect.name != "postgresql":
        return  # SQLite and MySQL continue after the highest inserted id on their own
    with engine.begin() as conn:
        for t in _tables():
            if "id" in t.c and t.c.id.primary_key:
                conn.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('{t.name}', 'id'), "
                    f"COALESCE((SELECT MAX(id) FROM {t.name}), 1), "
                    f"(SELECT MAX(id) FROM {t.name}) IS NOT NULL)"
                ))


def _verify(expected: Dict[str, int], engine: Engine) -> List[str]:
    actual = row_counts(engine)
    return [f"{t}: expected {n} rows, found {actual.get(t, 0)}" for t, n in expected.items() if actual.get(t, 0) != n]


def transfer(source: Engine, target: Engine, replace: bool = False, out: Callable[[str], None] = print) -> Dict[str, int]:
    """Copy all application data from source to target. Returns rows copied per table."""
    if source.url.render_as_string(hide_password=False) == target.url.render_as_string(hide_password=False):
        raise PortabilityError("Source and target are the same database.")
    out(f"  source: {source.url.render_as_string(hide_password=True)}")
    out(f"  target: {target.url.render_as_string(hide_password=True)}")
    source_tables = set(inspect(source).get_table_names())
    source_cols = {name: {c["name"] for c in inspect(source).get_columns(name)} for name in source_tables}
    _prepare_target(target, replace, out)

    copied: Dict[str, int] = {}
    with source.connect() as src, target.begin() as dst:
        for t in _tables():
            if t.name not in source_tables:
                out(f"  - {t.name}: not in source, skipped")
                continue
            cols = [c for c in t.columns if c.name in source_cols[t.name]]
            rows = [dict(r._mapping) for r in src.execute(select(*cols))]
            for i in range(0, len(rows), BATCH):
                dst.execute(insert(t), rows[i:i + BATCH])
            copied[t.name] = len(rows)
            out(f"  ✓ {t.name}: {len(rows)} rows")
    _reset_sequences(target)
    problems = _verify(copied, target)
    if problems:
        raise PortabilityError("Row counts differ after the copy: " + "; ".join(problems))
    out(f"  verified: {sum(copied.values())} rows in {len(copied)} tables match the source")
    return copied


# ------------------------------------------------------------------------------- folder export/import

def _json_default(value):
    if isinstance(value, (datetime.date, datetime.datetime, datetime.time)):
        return value.isoformat()
    if isinstance(value, decimal.Decimal):
        return str(value)
    raise TypeError(f"cannot serialise {type(value).__name__}")


def export_data(engine: Engine, folder: Path, out: Callable[[str], None] = print) -> dict:
    """Writes <folder>/schema/ (snapshot) and <folder>/data/<table>.jsonl plus a manifest with checksums."""
    folder = Path(folder)
    data_dir = folder / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    save_snapshot(engine, folder / "schema")
    existing = set(inspect(engine).get_table_names())
    manifest = {"format_version": 1, "source": engine.url.render_as_string(hide_password=True),
                "source_dialect": engine.dialect.name,
                "exported_at": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat(),
                "tables": {}}
    with engine.connect() as conn:
        for t in _tables():
            if t.name not in existing:
                continue
            cols = {c["name"] for c in inspect(engine).get_columns(t.name)}
            selected = [c for c in t.columns if c.name in cols]
            path = data_dir / f"{t.name}.jsonl"
            count = 0
            with path.open("w", encoding="utf-8", newline="\n") as fh:
                for row in conn.execute(select(*selected).order_by(*[c for c in t.primary_key.columns])):
                    fh.write(json.dumps(dict(row._mapping), default=_json_default, ensure_ascii=False) + "\n")
                    count += 1
            manifest["tables"][t.name] = {"rows": count, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            out(f"  ✓ {t.name}: {count} rows")
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    out(f"  exported {sum(v['rows'] for v in manifest['tables'].values())} rows to {folder}")
    return manifest


def _from_json(column, value):
    if value is None:
        return None
    try:
        py = column.type.python_type
    except NotImplementedError:  # pragma: no cover
        return value
    if py is datetime.datetime:
        return datetime.datetime.fromisoformat(value)
    if py is datetime.date:
        return datetime.date.fromisoformat(value)
    if py is decimal.Decimal:
        return decimal.Decimal(value)
    return value


def import_data(engine: Engine, folder: Path, replace: bool = False, out: Callable[[str], None] = print) -> Dict[str, int]:
    folder = Path(folder)
    manifest_file = folder / "manifest.json"
    if not manifest_file.exists():
        raise PortabilityError(f"{manifest_file} not found - is this a folder made by 'export-data'?")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    for name, meta in manifest["tables"].items():  # integrity check before touching the target
        path = folder / "data" / f"{name}.jsonl"
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != meta["sha256"]:
            raise PortabilityError(f"{path} is missing or was modified after export (checksum mismatch).")
    out(f"  source export: {manifest['source']} ({manifest['exported_at']})")
    out(f"  target       : {engine.url.render_as_string(hide_password=True)}")
    _prepare_target(engine, replace, out)
    imported: Dict[str, int] = {}
    with engine.begin() as conn:
        for t in _tables():
            if t.name not in manifest["tables"]:
                continue
            rows = []
            with (folder / "data" / f"{t.name}.jsonl").open(encoding="utf-8") as fh:
                for line in fh:
                    raw = json.loads(line)
                    rows.append({k: _from_json(t.c[k], v) for k, v in raw.items() if k in t.c})
            for i in range(0, len(rows), BATCH):
                conn.execute(insert(t), rows[i:i + BATCH])
            imported[t.name] = len(rows)
            out(f"  ✓ {t.name}: {len(rows)} rows")
    _reset_sequences(engine)
    problems = _verify({k: v["rows"] for k, v in manifest["tables"].items() if k in imported}, engine)
    if problems:
        raise PortabilityError("Row counts differ after import: " + "; ".join(problems))
    out(f"  verified: {sum(imported.values())} rows in {len(imported)} tables")
    return imported
