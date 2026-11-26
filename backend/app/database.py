import glob
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from app.config import settings

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _ensure_psycopg_available() -> None:
    """psycopg ships a compiled 'binary' driver. Where Windows Application Control blocks that DLL,
    fall back to psycopg's pure-Python driver using the libpq.dll that every PostgreSQL install
    has in its bin folder. On normal machines the first import simply succeeds."""
    try:
        import psycopg  # noqa: F401
        return
    except ImportError:
        if os.name != "nt":
            raise
    candidates = sorted(glob.glob(r"C:\Program Files\PostgreSQL\*\bin\libpq.dll"), reverse=True)
    if not candidates:
        raise ImportError("psycopg could not load its driver and no PostgreSQL libpq.dll was found; "
                          "install PostgreSQL client tools or allow psycopg's binary package.")
    bin_dir = os.path.dirname(candidates[0])
    os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")
    os.environ["PSYCOPG_IMPL"] = "python"
    if hasattr(os, "add_dll_directory"):
        os.add_dll_directory(bin_dir)
    # The failed first import leaves half-initialised psycopg modules behind, including a cached
    # "libpq not found" lookup; drop them so the retry starts clean with the new PATH.
    import sys
    for name in list(sys.modules):
        if name == "psycopg" or name.startswith(("psycopg.", "psycopg_binary")):
            del sys.modules[name]
    import psycopg  # noqa: F401  (raises if this did not help)


def normalize_url(url: str) -> str:
    """Resolve relative SQLite paths against backend/ so the app finds the same file from any cwd."""
    if url.startswith("sqlite:///."):
        rel_path = url.split("sqlite:///", 1)[1]
        abs_path = os.path.normpath(os.path.join(BACKEND_DIR, rel_path))
        return f"sqlite:///{abs_path.replace(os.sep, '/')}"
    return url


def make_engine(url: str):
    """Engine for any supported database URL (SQLite, PostgreSQL via psycopg, MySQL via PyMySQL)."""
    url = normalize_url(url)
    connect_args = {}
    if url.startswith("sqlite"):
        connect_args = {"check_same_thread": False}
    elif url.startswith("postgresql+psycopg"):
        _ensure_psycopg_available()
    return create_engine(url, connect_args=connect_args, pool_pre_ping=True)


engine = make_engine(settings.DATABASE_URL)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
