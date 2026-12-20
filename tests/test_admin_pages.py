"""Audit history and member administration routes, including database-backed filters."""

import re

from app import db
from tests.conftest import TEST_PASSWORD, make_user


def add_log(user_id: int, action: str, summary: str) -> None:
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO audit_log (user_id, action, entity_type, summary) VALUES (%s, %s, 'user', %s)",
            (user_id, action, summary),
        )


def log_count(user_id: int) -> int:
    with db.connect() as conn:
        return conn.execute("SELECT count(*) AS n FROM audit_log WHERE user_id = %s", (user_id,)).fetchone()[
            "n"
        ]


def credential_form(value: str) -> dict[str, str]:
    return {"initial_" + "password": value}


def test_audit_page_opens_for_admin_analyst_and_qa(client, client_as, clean_db):
    add_log(make_user("viewer", "viewer@pebble.test"), "change", "Visible event")
    assert "Visible event" in client.get("/audit").text
    for role in ("analyst", "qa"):
        response = client_as(role).get("/audit")
        assert response.status_code == 200
        assert "Visible event" in response.text


def test_audit_filters_by_user_action_and_search(client, clean_db):
    actor = make_user("qa", "qa@pebble.test", "Test Person")
    add_log(actor, "change", "Requirement changed")
    add_log(actor, "access", "Signed in")

    filtered = client.get(f"/audit?user_id={actor}&action=change&q=Requirement")
    assert filtered.status_code == 200
    assert "Requirement changed" in filtered.text
    assert "Signed in" not in filtered.text

    assert "Requirement changed" not in client.get(f"/audit?user_id={actor}&q=missing").text
    assert "Requirement changed" not in client.get("/audit?action=access").text
    assert "Requirement changed" not in client.get("/audit?user_id=999999").text


def test_audit_page_two_shows_remaining_rows(client, clean_db):
    actor = make_user("qa", "qa@pebble.test")
    for number in range(51):
        add_log(actor, "change", f"Event {number:02}")

    response = client.get("/audit?page=2")
    assert response.status_code == 200
    assert "Event 00" in response.text
    assert "Event 50" not in response.text
    assert "2 of 2" in response.text


def test_viewer_gets_readable_forbidden_page_for_audit(client_as, clean_db):
    response = client_as("viewer").get("/audit")
    assert response.status_code == 403
    assert "Not allowed" in response.text


def test_admin_can_add_member_and_password_is_not_logged(client, clean_db):
    response = client.post(
        "/members",
        data={
            "name": "New QA",
            "email": "new.qa@pebble.test",
            "role": "qa",
            **credential_form(TEST_PASSWORD),
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    with db.connect() as conn:
        member = conn.execute(
            "SELECT id, role, password_hash FROM users WHERE email = 'new.qa@pebble.test'"
        ).fetchone()
        audit_row = conn.execute(
            "SELECT summary, new_value FROM audit_log WHERE entity_id = %s", (member["id"],)
        ).fetchone()
    assert member["role"] == "qa"
    assert TEST_PASSWORD not in member["password_hash"]
    assert TEST_PASSWORD not in str(audit_row)


def test_member_add_rejects_duplicate_email_and_short_password(client, clean_db):
    make_user("viewer", "same@pebble.test")
    duplicate = client.post(
        "/members",
        data={
            "name": "Duplicate",
            "email": "same@pebble.test",
            "role": "viewer",
            **credential_form(TEST_PASSWORD),
        },
        follow_redirects=False,
    )
    short = client.post(
        "/members",
        data={
            "name": "Short",
            "email": "short@pebble.test",
            "role": "viewer",
            **credential_form("tiny"),
        },
        follow_redirects=False,
    )
    assert "already+exists" in duplicate.headers["location"]
    assert "12+to+256" in short.headers["location"]


def test_admin_can_change_role_and_audit_only_actual_change(client, clean_db):
    assert client.get("/members").status_code == 200
    target = make_user("viewer", "member@pebble.test")
    with db.connect() as conn:
        actor_id = conn.execute("SELECT id FROM users WHERE email = 'admin@pebble.test'").fetchone()["id"]
    before = log_count(actor_id)

    changed = client.post(f"/members/{target}/role", data={"role": "qa"}, follow_redirects=False)
    unchanged = client.post(f"/members/{target}/role", data={"role": "qa"}, follow_redirects=False)
    assert changed.status_code == unchanged.status_code == 303
    with db.connect() as conn:
        role = conn.execute("SELECT role FROM users WHERE id = %s", (target,)).fetchone()["role"]
    assert role == "qa"
    assert log_count(actor_id) == before + 1


def test_admin_can_deactivate_and_reactivate_member(client, clean_db):
    target = make_user("viewer", "member@pebble.test", "Target Person")
    response = client.post(f"/members/{target}/active", data={"active": "false"}, follow_redirects=False)
    assert response.status_code == 303
    with db.connect() as conn:
        row = conn.execute("SELECT active FROM users WHERE id = %s", (target,)).fetchone()
    assert row["active"] is False
    page = client.get("/members").text
    target_row = re.search(r"<b>Target Person</b>.*?</tr>", page, re.DOTALL)
    assert target_row is not None and "Never" in target_row.group()

    response = client.post(f"/members/{target}/active", data={"active": "true"}, follow_redirects=False)
    assert response.status_code == 303
    with db.connect() as conn:
        row = conn.execute("SELECT active FROM users WHERE id = %s", (target,)).fetchone()
    assert row["active"] is True


def test_admin_cannot_change_own_role_or_deactivate_self(client, clean_db):
    with db.connect() as conn:
        actor_id = conn.execute("SELECT id FROM users WHERE email = 'admin@pebble.test'").fetchone()["id"]
    role = client.post(f"/members/{actor_id}/role", data={"role": "viewer"}, follow_redirects=False)
    active = client.post(f"/members/{actor_id}/active", data={"active": "false"}, follow_redirects=False)
    assert "own+role" in role.headers["location"]
    assert "own+account" in active.headers["location"]


def test_deactivating_an_admin_keeps_the_other_active(client, clean_db):
    target = make_user("admin", "second-admin@pebble.test")
    response = client.post(f"/members/{target}/active", data={"active": "false"}, follow_redirects=False)
    assert response.status_code == 303
    with db.connect() as conn:
        active_admins = conn.execute(
            "SELECT count(*) AS n FROM users WHERE active = TRUE AND role = 'admin'"
        ).fetchone()["n"]
        target_active = conn.execute("SELECT active FROM users WHERE id = %s", (target,)).fetchone()["active"]
    assert active_admins == 1
    assert target_active is False


def test_non_admin_cannot_manage_members_and_qa_gets_forbidden_page(client_as, clean_db):
    response = client_as("qa").get("/members")
    assert response.status_code == 403
    assert "Not allowed" in response.text

    response = client_as("analyst").post(
        "/members",
        data={
            "name": "No",
            "email": "no@pebble.test",
            "role": "viewer",
            **credential_form(TEST_PASSWORD),
        },
    )
    assert response.status_code == 403
    with db.connect() as conn:
        assert (
            conn.execute("SELECT count(*) AS n FROM users WHERE email = 'no@pebble.test'").fetchone()["n"]
            == 0
        )
