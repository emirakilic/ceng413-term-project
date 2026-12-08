"""Database access.

The connection string comes only from the DATABASE_URL environment variable,
which VibeHub injects when the postgres component is linked to the service.
Nothing about the database (host, user, password) is written in the code.

Each call opens a short-lived connection. That keeps the code simple and means
the database host name is looked up again every time, so the app keeps working
after the database pod restarts (a VibeHub rule).
"""

import logging
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

log = logging.getLogger("tracker.db")

SCHEMA_FILE = Path(__file__).with_name("schema.sql")


def database_url() -> str:
    return os.environ.get("DATABASE_URL", "")


def is_configured() -> bool:
    return bool(database_url())


def connect() -> psycopg.Connection:
    """Open a new connection. Use it in a `with` block so it is always closed."""
    if not is_configured():
        raise RuntimeError("DATABASE_URL is not set")
    return psycopg.connect(database_url(), row_factory=dict_row, connect_timeout=5)


def init_schema() -> None:
    """Create the tables if they do not exist yet."""
    with connect() as conn:
        conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
    log.info("db: schema ready")


def ping() -> bool:
    """True when the database answers a trivial query."""
    if not is_configured():
        return False
    try:
        with connect() as conn:
            conn.execute("SELECT 1")
        return True
    except psycopg.Error as exc:
        log.warning("db: ping failed: %s", exc.__class__.__name__)
        return False
