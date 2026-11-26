"""DairySathi backend command line.

    python -m app [--checkdbschema] [--yes] [--host 0.0.0.0] [--port 8000] [--reload]
        Start the API server. With --checkdbschema the live database is compared with the stored
        schema in backend/schema/ first, and you are asked before the stored schema is overwritten.

    python -m app checkdb [--database-url URL]          test the connection and report database health
    python -m app migrate [--database-url URL]          bring a database up to the current schema
    python -m app schema check [--schema-dir DIR]       compare only; exit code 1 if anything differs
    python -m app schema save  [--schema-dir DIR]       store the current database schema
    python -m app transfer --to URL [--from URL] [--replace] [--yes]
                                                        copy all data between databases / machines
    python -m app export-data DIR [--database-url URL]  schema + all rows into a folder
    python -m app import-data DIR [--database-url URL] [--replace] [--yes]
    python -m app sms-test --to MOBILE [--message TEXT] [--wait 30]
                                                        send one SMS through the configured gateway

Database URLs look like:
    postgresql+psycopg://USER:PASSWORD@HOST:5432/dairysathi_db
    sqlite:///./dairysathi.db
    mysql+pymysql://USER:PASSWORD@HOST:3306/dairysathi_db?charset=utf8mb4
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

COMMANDS = {"serve", "checkdb", "migrate", "schema", "transfer", "export-data", "import-data", "sms-test"}


def _engine(url: str | None):
    from app.database import engine, make_engine
    return make_engine(url) if url else engine


def _confirm_destructive(message: str, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    print(message)
    try:
        return input("Type 'yes' to continue: ").strip().lower() == "yes"
    except EOFError:
        return False


def cmd_serve(args) -> int:
    if args.checkdbschema:
        from app.database import engine
        from app.schema_check import run_schema_check
        if not run_schema_check(engine, Path(args.schema_dir), assume_yes=args.yes):
            print("Server not started.")
            return 1
        print()
    import uvicorn
    options = {}
    if args.forwarded_allow_ips:  # behind nginx/Docker: trust X-Forwarded-For so the real client IP is used
        options.update(proxy_headers=True, forwarded_allow_ips=args.forwarded_allow_ips)
    uvicorn.run("app.main:app", host=args.host, port=args.port, reload=args.reload,
                reload_dirs=[str(Path(__file__).resolve().parent)] if args.reload else None, **options)
    return 0


def cmd_checkdb(args) -> int:
    """Connectivity + health report for the configured (or given) database. Exit 1 on any problem."""
    from sqlalchemy import inspect, text
    from app.schema_check import capture_schema, check_models, diff_schemas, load_snapshot
    from app.data_portability import row_counts
    try:
        engine = _engine(args.database_url)
    except Exception as exc:  # e.g. driver missing
        print(f"FAIL  cannot create a database engine: {exc}")
        return 1
    print(f"Database      : {engine.url.render_as_string(hide_password=True)}")
    try:
        with engine.connect() as conn:
            if engine.dialect.name == "sqlite":
                version = "SQLite " + conn.execute(text("select sqlite_version()")).scalar()
            else:
                version = str(conn.execute(text("select version()")).scalar()).split(",")[0]
    except Exception as exc:
        message = str(exc).splitlines()[0]
        hints = {
            "password authentication failed": "wrong user/password in DATABASE_URL (backend/.env)",
            "does not exist": "database not created yet: python -m app migrate --create-database",
            "Connection refused": "database server not running or not listening on that host/port",
            "timeout": "host unreachable: check the IP address, network and firewall",
            "could not translate host name": "unknown host name in DATABASE_URL",
            "unable to open database file": "SQLite file path not writable / folder missing",
        }
        hint = next((h for k, h in hints.items() if k.lower() in str(exc).lower()), None)
        print(f"Connection    : FAILED - {message}")
        if hint:
            print(f"Likely cause  : {hint}")
        return 1
    print(f"Connection    : OK ({version})")

    tables = inspect(engine).get_table_names()
    counts = row_counts(engine)
    print(f"Tables        : {len(tables)}")
    if counts:
        main = ["cooperatives", "farmers", "milk_collections", "payment_settlements", "cattle", "notifications"]
        print("Rows          : " + ", ".join(f"{t} {counts[t]}" for t in main if t in counts))
    live = capture_schema(engine)
    errors, warnings = check_models(engine, live)
    if errors:
        print("Application   : PROBLEM - run: python -m app migrate")
        for e in errors:
            print(f"                ! {e}")
    else:
        print("Application   : OK - every table and column the app needs exists")
    for w in warnings:
        print(f"                note: {w}")
    stored = load_snapshot(Path(args.schema_dir))
    if stored is None:
        print("Stored schema : none yet (python -m app schema save, or start with --checkdbschema)")
    else:
        changes = diff_schemas(stored, live)
        print("Stored schema : matches" if not changes else
              f"Stored schema : {len(changes)} difference(s) - see: python -m app schema check")
    return 1 if errors else 0


def _create_postgres_database_if_missing(engine) -> None:
    """For a brand-new PostgreSQL server: create the database named in the URL if it does not exist."""
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError
    from app.database import make_engine
    try:
        with engine.connect():
            return
    except OperationalError as exc:
        if "does not exist" not in str(exc):
            raise
    name = engine.url.database
    admin = make_engine(engine.url.set(database="postgres").render_as_string(hide_password=False))
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f"CREATE DATABASE \"{name}\" ENCODING 'UTF8'"))
    admin.dispose()
    print(f"Created database {name}")


def cmd_migrate(args) -> int:
    from app.migrate import run_migrations
    engine = _engine(args.database_url)
    if args.create_database and engine.dialect.name == "postgresql":
        _create_postgres_database_if_missing(engine)
    run_migrations(engine)
    return 0


def cmd_schema(args) -> int:
    from app.schema_check import capture_schema, check_models, diff_schemas, load_snapshot, save_snapshot
    engine = _engine(args.database_url)
    schema_dir = Path(args.schema_dir)
    if args.action == "save":
        manifest = save_snapshot(engine, schema_dir)
        print(f"Saved {manifest['table_count']} tables from {manifest['database']} to {schema_dir}")
        return 0
    live = capture_schema(engine)
    errors, warnings = check_models(engine, live)
    for e in errors:
        print(f"ERROR  {e}")
    for w in warnings:
        print(f"NOTE   {w}")
    stored = load_snapshot(schema_dir)
    if stored is None:
        print(f"No stored schema in {schema_dir} (run: python -m app schema save)")
        return 1
    changes = diff_schemas(stored, live)
    for c in changes:
        print(f"DIFF   {c}")
    print("Database matches the stored schema." if not changes else f"{len(changes)} difference(s) from the stored schema.")
    return 1 if (changes or errors) else 0


def cmd_transfer(args) -> int:
    from app.data_portability import PortabilityError, transfer
    source, target = _engine(args.source), _engine(args.target)
    if args.replace and not _confirm_destructive(
            f"--replace deletes every row in {target.url.render_as_string(hide_password=True)} before copying.", args.yes):
        print("Cancelled.")
        return 1
    try:
        transfer(source, target, replace=args.replace)
    except PortabilityError as exc:
        print(f"ERROR: {exc}")
        return 1
    return 0


def cmd_export(args) -> int:
    from app.data_portability import export_data
    export_data(_engine(args.database_url), Path(args.folder))
    return 0


def cmd_import(args) -> int:
    from app.data_portability import PortabilityError, import_data
    target = _engine(args.database_url)
    if args.replace and not _confirm_destructive(
            f"--replace deletes every row in {target.url.render_as_string(hide_password=True)} before importing.", args.yes):
        print("Cancelled.")
        return 1
    try:
        import_data(target, Path(args.folder), replace=args.replace)
    except PortabilityError as exc:
        print(f"ERROR: {exc}")
        return 1
    return 0


def cmd_sms_test(args, sleep=None) -> int:
    """Send one SMS with the gateway from backend/.env and report what happened (exit 1 on failure)."""
    import time
    from app.sms_service import get_sms_provider, mask_phone_number, to_e164
    from app.config import settings
    sleep = sleep or time.sleep
    provider = get_sms_provider()
    try:
        print(f"Gateway   : {provider.display_name}")
        if provider.is_mock:
            print("            SMS_PROVIDER=simulated - nothing is sent to phones. "
                  "Set SMS_PROVIDER=twilio and the TWILIO_* settings in backend/.env.")
        number = to_e164(args.to, settings.SMS_DEFAULT_COUNTRY_CODE)
        masked = mask_phone_number(args.to).replace("•", "*")  # ASCII: Windows consoles may not show bullets
        print(f"To        : {masked}" + ("" if number else "  (not a valid mobile number)"))
        result = provider.send_single(args.to, args.message)
        if not result["success"]:
            print(f"Result    : FAILED - {result['error_message']}")
            return 1
        print(f"Result    : accepted ({result['status']}), message id {result['provider_ref']}")
        if provider.is_mock or args.wait <= 0:
            return 0
        state, waited = result["status"], 0
        while state not in ("delivered", "failed", "cancelled") and waited < args.wait:
            sleep(3)
            waited += 3
            report = provider.fetch_status(result["provider_ref"])
            if report["status"] and report["status"] != state:
                state = report["status"]
                print(f"Status    : {state}" + (f" - {report['error_message']}" if report.get("error_message") else ""))
        if state not in ("delivered", "failed", "cancelled"):
            print(f"Status    : still '{state}' after {args.wait}s (operators can take minutes; check the SMS page later)")
        return 1 if state == "failed" else 0
    finally:
        provider.close()


def build_parser() -> argparse.ArgumentParser:
    from app.schema_check import DEFAULT_SCHEMA_DIR
    parser = argparse.ArgumentParser(prog="python -m app", description="DairySathi backend",
                                     formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="start the API server (default)")
    serve.add_argument("--checkdbschema", action="store_true",
                       help="compare the database with backend/schema/ before starting and ask before overwriting")
    serve.add_argument("--yes", action="store_true", help="answer yes to every question (non-interactive)")
    serve.add_argument("--schema-dir", default=str(DEFAULT_SCHEMA_DIR))
    serve.add_argument("--host", default="0.0.0.0")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true", help="restart automatically when code changes (development)")
    serve.add_argument("--forwarded-allow-ips", help="behind a reverse proxy: proxy IPs to trust for X-Forwarded-For ('*' in Docker)")
    serve.set_defaults(func=cmd_serve)

    chk = sub.add_parser("checkdb", help="test the database connection and report its health")
    chk.add_argument("--database-url", help="check this database instead of DATABASE_URL from backend/.env")
    chk.add_argument("--schema-dir", default=str(DEFAULT_SCHEMA_DIR))
    chk.set_defaults(func=cmd_checkdb)

    mig = sub.add_parser("migrate", help="create/upgrade the schema (never drops data)")
    mig.add_argument("--database-url")
    mig.add_argument("--create-database", action="store_true", help="PostgreSQL: create the database if it does not exist")
    mig.set_defaults(func=cmd_migrate)

    sch = sub.add_parser("schema", help="check or save the stored schema")
    sch.add_argument("action", choices=["check", "save"])
    sch.add_argument("--schema-dir", default=str(DEFAULT_SCHEMA_DIR))
    sch.add_argument("--database-url")
    sch.set_defaults(func=cmd_schema)

    tr = sub.add_parser("transfer", help="copy all data from one database to another")
    tr.add_argument("--from", dest="source", help="source URL (default: DATABASE_URL from .env)")
    tr.add_argument("--to", dest="target", required=True, help="target URL")
    tr.add_argument("--replace", action="store_true", help="delete the target's rows first")
    tr.add_argument("--yes", action="store_true")
    tr.set_defaults(func=cmd_transfer)

    ex = sub.add_parser("export-data", help="write schema + all rows to a folder")
    ex.add_argument("folder")
    ex.add_argument("--database-url")
    ex.set_defaults(func=cmd_export)

    im = sub.add_parser("import-data", help="load a folder made by export-data")
    im.add_argument("folder")
    im.add_argument("--database-url")
    im.add_argument("--replace", action="store_true")
    im.add_argument("--yes", action="store_true")
    im.set_defaults(func=cmd_import)

    sms = sub.add_parser("sms-test", help="send one test SMS through the configured gateway (Twilio)")
    sms.add_argument("--to", required=True, help="mobile number, e.g. 9845012345 or +919845012345")
    sms.add_argument("--message", default="DairySathi test message: your SMS gateway is working.")
    sms.add_argument("--wait", type=int, default=30, help="seconds to wait for a delivery report (0 = do not wait)")
    sms.set_defaults(func=cmd_sms_test)
    return parser


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in COMMANDS and argv[0] not in ("-h", "--help"):
        argv = ["serve", *argv]  # `python -m app --checkdbschema` == `python -m app serve --checkdbschema`
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
