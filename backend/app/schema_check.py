"""Database schema snapshot and verification.

The stored schema lives in ``backend/schema/`` (one JSON file per table, a manifest and a readable
``schema.sql``). ``python -m app --checkdbschema`` compares the live database with it before the
server starts:

* differences from the stored schema are listed and you are asked whether to overwrite the stored
  schema with the current one (the database itself is never modified by this check);
* tables/columns the application's models need but the database lacks are reported as errors, with
  the command that fixes them (``python -m app migrate``).

Works on SQLite, PostgreSQL and MySQL through SQLAlchemy's inspector.
"""
from __future__ import annotations

import datetime
import json
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from sqlalchemy import MetaData, inspect
from sqlalchemy.engine import Engine
from sqlalchemy.schema import CreateIndex, CreateTable

FORMAT_VERSION = 1
DEFAULT_SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schema"


# ------------------------------------------------------------------------------- capture

def _type_str(sa_type, dialect) -> str:
    try:
        return sa_type.compile(dialect=dialect).upper()
    except Exception:  # pragma: no cover - exotic reflected types
        return str(sa_type).upper()


def _default_str(default) -> Optional[str]:
    if default is None:
        return None
    text = str(default).strip()
    while text.startswith("(") and text.endswith(")"):
        text = text[1:-1].strip()
    return text


def capture_schema(engine: Engine) -> dict:
    """Structured description of every table in the live database (deterministic ordering)."""
    insp = inspect(engine)
    dialect = engine.dialect
    tables: Dict[str, dict] = {}
    for name in sorted(insp.get_table_names()):
        columns = {}
        for col in insp.get_columns(name):
            columns[col["name"]] = {
                "type": _type_str(col["type"], dialect),
                "nullable": bool(col.get("nullable", True)),
                "default": _default_str(col.get("default")),
            }
        pk = insp.get_pk_constraint(name) or {}
        foreign_keys = sorted(
            (
                {"columns": list(fk["constrained_columns"]),
                 "references": f"{fk['referred_table']}({', '.join(fk['referred_columns'])})"}
                for fk in insp.get_foreign_keys(name)
            ),
            key=lambda fk: (fk["columns"], fk["references"]),
        )
        indexes = {
            idx["name"]: {"columns": list(idx["column_names"]), "unique": bool(idx.get("unique"))}
            for idx in insp.get_indexes(name) if idx.get("name")
        }
        try:
            uniques = sorted(sorted(u["column_names"]) for u in insp.get_unique_constraints(name))
        except NotImplementedError:  # pragma: no cover
            uniques = []
        tables[name] = {
            "columns": columns,
            "primary_key": list(pk.get("constrained_columns") or []),
            "foreign_keys": foreign_keys,
            "indexes": dict(sorted(indexes.items())),
            "unique_constraints": uniques,
        }
    return {"format_version": FORMAT_VERSION, "dialect": dialect.name, "tables": tables}


def _ddl(engine: Engine) -> str:
    """CREATE TABLE / CREATE INDEX statements for the live database, for humans to read."""
    meta = MetaData()
    meta.reflect(bind=engine)
    parts = [f"-- DairySathi database schema ({engine.dialect.name}). Generated; do not edit by hand.\n"]
    for table in meta.sorted_tables:
        parts.append(str(CreateTable(table).compile(engine)).strip() + ";\n")
        for index in sorted(table.indexes, key=lambda i: i.name or ""):
            parts.append(str(CreateIndex(index).compile(engine)).strip() + ";\n")
    return "\n".join(parts)


# ------------------------------------------------------------------------------- store / load

def save_snapshot(engine: Engine, schema_dir: Path = DEFAULT_SCHEMA_DIR, snapshot: Optional[dict] = None) -> dict:
    """Writes the snapshot to schema_dir (removing files of tables that no longer exist)."""
    snapshot = snapshot or capture_schema(engine)
    schema_dir = Path(schema_dir)
    tables_dir = schema_dir / "tables"
    tables_dir.mkdir(parents=True, exist_ok=True)
    for stale in tables_dir.glob("*.json"):
        if stale.stem not in snapshot["tables"]:
            stale.unlink()
    for name, table in snapshot["tables"].items():
        (tables_dir / f"{name}.json").write_text(json.dumps(table, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest = {
        "format_version": snapshot["format_version"],
        "dialect": snapshot["dialect"],
        "database": engine.url.render_as_string(hide_password=True),
        "captured_at": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat(),
        "table_count": len(snapshot["tables"]),
        "tables": sorted(snapshot["tables"]),
    }
    (schema_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (schema_dir / "schema.sql").write_text(_ddl(engine), encoding="utf-8")
    return manifest


def load_snapshot(schema_dir: Path = DEFAULT_SCHEMA_DIR) -> Optional[dict]:
    schema_dir = Path(schema_dir)
    manifest_file = schema_dir / "manifest.json"
    if not manifest_file.exists():
        return None
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    tables = {
        f.stem: json.loads(f.read_text(encoding="utf-8"))
        for f in sorted((schema_dir / "tables").glob("*.json"))
    }
    return {"format_version": manifest.get("format_version"), "dialect": manifest.get("dialect"),
            "tables": tables, "manifest": manifest}


# ------------------------------------------------------------------------------- compare

def _fmt_col(c: dict) -> str:
    text = f"{c['type']} {'NULL' if c['nullable'] else 'NOT NULL'}"
    return text + (f" DEFAULT {c['default']}" if c.get("default") is not None else "")


def diff_schemas(stored: dict, live: dict) -> List[str]:
    """Human-readable differences; '+' = only in the live database, '-' = only in the stored schema."""
    changes: List[str] = []
    s_tables, l_tables = stored["tables"], live["tables"]
    for name in sorted(set(l_tables) - set(s_tables)):
        changes.append(f"+ table {name} ({len(l_tables[name]['columns'])} columns)")
    for name in sorted(set(s_tables) - set(l_tables)):
        changes.append(f"- table {name}")
    for name in sorted(set(s_tables) & set(l_tables)):
        s, l = s_tables[name], l_tables[name]
        for col in sorted(set(l["columns"]) - set(s["columns"])):
            changes.append(f"~ {name}: + column {col} {_fmt_col(l['columns'][col])}")
        for col in sorted(set(s["columns"]) - set(l["columns"])):
            changes.append(f"~ {name}: - column {col}")
        for col in sorted(set(s["columns"]) & set(l["columns"])):
            sc, lc = s["columns"][col], l["columns"][col]
            for key in ("type", "nullable", "default"):
                if sc.get(key) != lc.get(key):
                    changes.append(f"~ {name}.{col}: {key} {sc.get(key)!r} -> {lc.get(key)!r}")
        if s["primary_key"] != l["primary_key"]:
            changes.append(f"~ {name}: primary key {s['primary_key']} -> {l['primary_key']}")
        s_fk = {(tuple(f["columns"]), f["references"]) for f in s["foreign_keys"]}
        l_fk = {(tuple(f["columns"]), f["references"]) for f in l["foreign_keys"]}
        changes += [f"~ {name}: + foreign key {list(c)} -> {r}" for c, r in sorted(l_fk - s_fk)]
        changes += [f"~ {name}: - foreign key {list(c)} -> {r}" for c, r in sorted(s_fk - l_fk)]
        for idx in sorted(set(l["indexes"]) - set(s["indexes"])):
            i = l["indexes"][idx]
            changes.append(f"~ {name}: + {'unique ' if i['unique'] else ''}index {idx} {i['columns']}")
        for idx in sorted(set(s["indexes"]) - set(l["indexes"])):
            changes.append(f"~ {name}: - index {idx}")
        for idx in sorted(set(s["indexes"]) & set(l["indexes"])):
            if s["indexes"][idx] != l["indexes"][idx]:
                changes.append(f"~ {name}: index {idx} {s['indexes'][idx]} -> {l['indexes'][idx]}")
        s_uq = {tuple(u) for u in s["unique_constraints"]}
        l_uq = {tuple(u) for u in l["unique_constraints"]}
        changes += [f"~ {name}: + unique constraint {list(u)}" for u in sorted(l_uq - s_uq)]
        changes += [f"~ {name}: - unique constraint {list(u)}" for u in sorted(s_uq - l_uq)]
    return changes


def check_models(engine: Engine, live: Optional[dict] = None) -> Tuple[List[str], List[str]]:
    """(errors, warnings): what the application's SQLAlchemy models need vs what the database has."""
    from app.database import Base
    from app import models  # noqa: F401  (registers every table on Base.metadata)

    live = live or capture_schema(engine)
    errors: List[str] = []
    warnings: List[str] = []
    for table in Base.metadata.sorted_tables:
        db_table = live["tables"].get(table.name)
        if db_table is None:
            errors.append(f"missing table {table.name}")
            continue
        missing = [c.name for c in table.columns if c.name not in db_table["columns"]]
        if missing:
            errors.append(f"{table.name}: missing column(s) {', '.join(missing)}")
        db_unique_sets = {tuple(sorted(u)) for u in db_table["unique_constraints"]} | {
            tuple(sorted(i["columns"])) for i in db_table["indexes"].values() if i["unique"]
        }
        for constraint in table.constraints:
            cols = getattr(constraint, "columns", None)
            if constraint.__class__.__name__ == "UniqueConstraint" and cols is not None:
                key = tuple(sorted(c.name for c in cols))
                if key not in db_unique_sets:
                    warnings.append(f"{table.name}: unique rule on {list(key)} is not enforced by the database")
    return errors, warnings


# ------------------------------------------------------------------------------- interactive check

def _ask(question: str, default: bool, input_fn: Callable[[str], str]) -> bool:
    suffix = " [Y/n]: " if default else " [y/N]: "
    try:
        answer = input_fn(question + suffix).strip().lower()
    except EOFError:  # no terminal attached (service, CI): keep the safe default
        print("(no interactive input available, using the default answer)")
        return default
    if not answer:
        return default
    return answer in ("y", "yes")


def run_schema_check(engine: Engine, schema_dir: Path = DEFAULT_SCHEMA_DIR, assume_yes: bool = False,
                     input_fn: Callable[[str], str] = input, out: Callable[[str], None] = print) -> bool:
    """Interactive startup check. Returns True when the server should start, False to abort."""
    schema_dir = Path(schema_dir)
    live = capture_schema(engine)
    out("DairySathi database schema check")
    out(f"  database      : {engine.url.render_as_string(hide_password=True)} ({engine.dialect.name}, {len(live['tables'])} tables)")

    errors, warnings = check_models(engine, live)
    if errors:
        out("  application   : PROBLEM - the database is missing things the application needs:")
        for e in errors:
            out(f"      ! {e}")
        out("    Fix with: python -m app migrate   (creates missing tables/columns; never drops data)")
    else:
        out("  application   : OK - every table and column the application uses exists")
    for w in warnings:
        out(f"      note: {w}")

    stored = load_snapshot(schema_dir)
    if stored is None:
        out(f"  stored schema : none yet in {schema_dir}")
        if assume_yes or _ask("  Save the current database schema there now?", True, input_fn):
            manifest = save_snapshot(engine, schema_dir, live)
            out(f"  saved {manifest['table_count']} tables to {schema_dir}")
    else:
        m = stored.get("manifest", {})
        out(f"  stored schema : {schema_dir} (captured {m.get('captured_at', '?')} from {stored.get('dialect')}, {len(stored['tables'])} tables)")
        if stored.get("dialect") != live["dialect"]:
            out(f"    note: the stored schema came from {stored.get('dialect')} but the database is {live['dialect']}; column types will differ")
        changes = diff_schemas(stored, live)
        if not changes:
            out("  result        : no changes - the database matches the stored schema")
        else:
            out(f"  result        : {len(changes)} change(s) since the stored schema was saved")
            out("    (+ only in the database now, - only in the stored schema, ~ changed)")
            for c in changes:
                out(f"      {c}")
            if assume_yes or _ask(f"  Overwrite the stored schema in {schema_dir} with the current database schema?", False, input_fn):
                manifest = save_snapshot(engine, schema_dir, live)
                out(f"  stored schema overwritten ({manifest['table_count']} tables)")
            else:
                out("  stored schema kept unchanged")

    if errors and not assume_yes:
        return _ask("  The application may fail on the missing tables/columns. Start the server anyway?", False, input_fn)
    return True
