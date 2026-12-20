import os

import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def clean_db():
    """Tests that need Postgres use this. They are skipped when no database is set.

    In the CI pipeline a Postgres service is started and DATABASE_URL points to it.
    Locally:  docker compose up -d db   and
              export DATABASE_URL=postgresql://postgres@localhost:5432/postgres
    """
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL not set")
    db.init_schema()
    with db.connect() as conn:
        # TRUNCATE is not stopped by the audit log's trigger (it only blocks UPDATE and DELETE).
        conn.execute("TRUNCATE audit_log, users, projects RESTART IDENTITY CASCADE")
    yield


@pytest.fixture()
def no_db(monkeypatch):
    """Run a test as if no database were linked."""
    monkeypatch.delenv("DATABASE_URL", raising=False)


@pytest.fixture()
def project_id(clean_db):
    """A clean database with one project in it; returns the project id."""
    with db.connect() as conn:
        row = conn.execute("INSERT INTO projects (name) VALUES ('Mobile banking') RETURNING id").fetchone()
    return row["id"]
