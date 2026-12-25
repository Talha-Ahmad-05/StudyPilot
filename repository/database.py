"""SQLite connection management, migrations, and read-only shell queries."""

from collections.abc import Iterator
from config import DB_PATH,ensure_dirs,get_logger
from contextlib import contextmanager
from datetime import datetime,timezone
from pathlib import Path
from repository.schema import MIGRATIONS,SCHEMA_VERSION
from sqlite3 import connect,Connection,Error,Row

_logger=get_logger("database")
_ACTIVE_DB_PATH:Path|None=None

def _utc_now_iso()->str:
    """Return current UTC timestamp as ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def _resolve_path(db_path:Path|None)->Path:
    """Return explicit database path or default configured path."""
    target=db_path if db_path is not None else DB_PATH
    if target==DB_PATH:
        ensure_dirs()
    else:
        target.parent.mkdir(parents=True,exist_ok=True)
    return target

@contextmanager
def get_connection(db_path:Path|None=None)->Iterator[Connection]:
    """Yield a configured SQLite connection with foreign keys and WAL mode."""
    target=_resolve_path(db_path)
    conn=connect(str(target),timeout=10.0)
    conn.row_factory=Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def init_database(db_path:Path|None=None)->int:
    """Apply pending schema migrations idempotently and return schema version."""
    global _ACTIVE_DB_PATH
    target=_resolve_path(db_path)
    _ACTIVE_DB_PATH=target
    with get_connection(target) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_meta(version INTEGER PRIMARY KEY,applied_at TEXT NOT NULL)"
        )
        row=conn.execute("SELECT COALESCE(MAX(version),0) AS v FROM schema_meta").fetchone()
        current=int(row["v"]) if row is not None else 0
        for version in sorted(MIGRATIONS):
            if version<=current:
                continue
            for statement in MIGRATIONS[version]:
                conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_meta(version,applied_at) VALUES(?,?)",
                (version,_utc_now_iso()),
            )
            _logger.info("Applied schema migration v%d on %s",version,target.name)
            current=version
    return current

def get_schema_version(db_path:Path|None=None)->int:
    """Return highest applied schema version."""
    with get_connection(db_path) as conn:
        row=conn.execute("SELECT COALESCE(MAX(version),0) AS v FROM schema_meta").fetchone()
        return int(row["v"]) if row is not None else 0

def list_tables(db_path:Path|None=None)->set[str]:
    """Return names of all user tables in the database."""
    with get_connection(db_path) as conn:
        rows=conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
        return {str(r["name"]) for r in rows}

def get_overview_counts(db_path:Path|None=None)->dict[str,int]:
    """Return real record counts for courses, topics, and events."""
    with get_connection(db_path) as conn:
        counts:dict[str,int]={}
        for table in ("courses","topics","events"):
            row=conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()
            counts[table]=int(row["n"]) if row is not None else 0
        return counts

def get_database_status(db_path:Path|None=None)->tuple[str,bool]:
    """Return database health text and healthy flag."""
    try:
        version=get_schema_version(db_path)
        if version>=SCHEMA_VERSION:
            return (f"DB Ready (v{version})",True)
        return (f"DB Outdated (v{version})",False)
    except Error as exc:
        _logger.error("Database health check failed: %s",exc)
        return ("DB Error",False)

def close_database(db_path:Path|None=None)->None:
    """Flush WAL journal and close database cleanly on shutdown."""
    target=db_path if db_path is not None else _ACTIVE_DB_PATH
    if target is None or not target.exists():
        return
    try:
        conn=connect(str(target),timeout=5.0)
        try:
            conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
        finally:
            conn.close()
    except Error as exc:
        _logger.warning("WAL checkpoint skipped: %s",exc)
