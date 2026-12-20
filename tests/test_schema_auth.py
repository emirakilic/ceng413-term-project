"""The users and audit_log tables (app/schema.sql): the rules the database itself enforces.

Sign-in, roles and the audit log page come in their own changes; these tests only
check that the tables refuse what must never be stored.
"""

import psycopg
import pytest

from app import db


def add_user(email="emira@pebble.test", role="admin") -> int:
    with db.connect() as conn:
        return conn.execute(
            "INSERT INTO users (name, email, password_hash, role) VALUES ('Emira', %s, 'x', %s) RETURNING id",
            (email, role),
        ).fetchone()["id"]


def add_log(user_id: int | None = None) -> int:
    with db.connect() as conn:
        return conn.execute(
            "INSERT INTO audit_log (user_id, action, entity_type, entity_id, summary, old_value, new_value)"
            " VALUES (%s, 'change', 'requirement', 1, 'Changed the title', 'Old title', 'New title')"
            " RETURNING id",
            (user_id,),
        ).fetchone()["id"]


# --- users -----------------------------------------------------------------------------


def test_new_user_is_active_with_its_role(clean_db):
    user_id = add_user(role="qa")
    with db.connect() as conn:
        row = conn.execute("SELECT role, active FROM users WHERE id = %s", (user_id,)).fetchone()
    assert row == {"role": "qa", "active": True}


def test_email_must_be_stored_in_lower_case(clean_db):
    with pytest.raises(psycopg.errors.CheckViolation):
        add_user(email="Emira@Pebble.test")


def test_email_is_unique(clean_db):
    add_user(email="emira@pebble.test")
    with pytest.raises(psycopg.errors.UniqueViolation):
        add_user(email="emira@pebble.test")


def test_unknown_role_is_refused(clean_db):
    with pytest.raises(psycopg.errors.CheckViolation):
        add_user(role="superuser")


# --- audit_log ---------------------------------------------------------------------------


def test_log_row_keeps_old_and_new_value(clean_db):
    user_id = add_user()
    log_id = add_log(user_id)
    with db.connect() as conn:
        row = conn.execute(
            "SELECT user_id, action, old_value, new_value, at FROM audit_log WHERE id = %s", (log_id,)
        ).fetchone()
    assert (row["user_id"], row["action"], row["old_value"], row["new_value"]) == (
        user_id,
        "change",
        "Old title",
        "New title",
    )
    assert row["at"] is not None


def test_log_row_without_a_user(clean_db):
    """A failed sign-in has nobody signed in."""
    add_log(user_id=None)


def test_unknown_action_is_refused(clean_db):
    with pytest.raises(psycopg.errors.CheckViolation), db.connect() as conn:
        conn.execute("INSERT INTO audit_log (action, entity_type, summary) VALUES ('hack', 'user', 'x')")


def test_log_cannot_be_changed(clean_db):
    log_id = add_log()
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"), db.connect() as conn:
        conn.execute("UPDATE audit_log SET summary = 'Nothing happened' WHERE id = %s", (log_id,))


def test_log_cannot_be_deleted(clean_db):
    log_id = add_log()
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"), db.connect() as conn:
        conn.execute("DELETE FROM audit_log WHERE id = %s", (log_id,))


def test_user_with_log_entries_cannot_be_deleted(clean_db):
    """Users are made inactive instead; the log must always say who did what."""
    user_id = add_user()
    add_log(user_id)
    with pytest.raises(psycopg.errors.ForeignKeyViolation), db.connect() as conn:
        conn.execute("DELETE FROM users WHERE id = %s", (user_id,))


def test_schema_can_run_again(clean_db):
    """The app runs schema.sql on every start; a second run must not fail or lose rows."""
    add_log(add_user())
    db.init_schema()
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM audit_log").fetchone()["n"] == 1
