import os
import secrets

import pytest
from fastapi.testclient import TestClient

from app import auth, db, main
from app.main import app

# One password hash for every test user: scrypt is slow on purpose, so hash only once.
TEST_PASSWORD = secrets.token_urlsafe(16)  # random for every test session, never written down
_TEST_HASH = auth.hash_password(TEST_PASSWORD)


def make_user(role: str = "admin", email: str | None = None, name: str | None = None) -> int:
    """Add an active user straight to the database and return its id."""
    with db.connect() as conn:
        return conn.execute(
            "INSERT INTO users (name, email, password_hash, role) VALUES (%s, %s, %s, %s) RETURNING id",
            (name or role.title(), email or f"{role}@pebble.test", _TEST_HASH, role),
        ).fetchone()["id"]


def sign_in(c: TestClient, user_id: int) -> TestClient:
    c.cookies.set(auth.SESSION_COOKIE, auth.make_session(user_id))
    return c


@pytest.fixture(autouse=True)
def no_double_submit_window(monkeypatch):
    """Tests send the same form twice on purpose (e.g. "move up" twice); only
    tests/test_double_submit.py turns the double-submit guard on."""
    monkeypatch.setattr(main, "DUPLICATE_WINDOW", 0.0)
    main._recent_posts.clear()


@pytest.fixture()
def client(request):
    """A browser signed in as an admin (the existing tests run as admin).

    With a database it starts from a clean one (clean_db) and adds the admin.
    Without one there are no accounts and the pages need no sign-in.
    """
    with TestClient(app) as c:
        if os.environ.get("DATABASE_URL"):
            request.getfixturevalue("clean_db")
            sign_in(c, make_user("admin"))
        yield c


@pytest.fixture()
def anon_client(clean_db):
    """A browser that is not signed in."""
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def client_as(clean_db):
    """client_as("qa") -> a browser signed in as a new user with that role."""
    clients = []

    def make(role: str) -> TestClient:
        c = TestClient(app)
        c.__enter__()
        clients.append(c)
        return sign_in(c, make_user(role))

    yield make
    for c in clients:
        c.__exit__(None, None, None)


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
