from datetime import date
from urllib.parse import quote

import pytest

from app import db
from app.routers.sprints import next_state, parse_date

# --- Pure helpers (no database) ----------------------------------------------


@pytest.mark.parametrize(
    ("state", "expected"),
    [("planned", "active"), ("active", "closed"), ("closed", None)],
)
def test_next_state(state, expected):
    assert next_state(state) == expected


def test_parse_date():
    assert parse_date("") is None
    assert parse_date(" 2026-12-10 ") == date(2026, 12, 10)
    with pytest.raises(ValueError):
        parse_date("10/12/2026")


# --- Helpers that insert rows directly (the epic/requirement pages are not ready yet) ---


def make_project(name="Mobile banking") -> int:
    with db.connect() as conn:
        return conn.execute("INSERT INTO projects (name) VALUES (%s) RETURNING id", (name,)).fetchone()["id"]


def make_requirement(project_id: int, title="Daily limit 50,000 TL") -> int:
    with db.connect() as conn:
        epic_id = conn.execute(
            "INSERT INTO epics (project_id, title) VALUES (%s, 'Transfers') RETURNING id", (project_id,)
        ).fetchone()["id"]
        return conn.execute(
            "INSERT INTO requirements (epic_id, title) VALUES (%s, %s) RETURNING id", (epic_id, title)
        ).fetchone()["id"]


def make_sprint(client, project_id: int, name="Sprint 1") -> int:
    client.post(f"/projects/{project_id}/sprints", data={"name": name})
    with db.connect() as conn:
        return conn.execute(
            "SELECT id FROM sprints WHERE project_id = %s AND name = %s", (project_id, name)
        ).fetchone()["id"]


def sprint_state(sprint_id: int) -> str:
    with db.connect() as conn:
        return conn.execute("SELECT state FROM sprints WHERE id = %s", (sprint_id,)).fetchone()["state"]


def sprint_requirement_ids(sprint_id: int) -> list[int]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT requirement_id FROM sprint_requirements WHERE sprint_id = %s", (sprint_id,)
        ).fetchall()
    return [r["requirement_id"] for r in rows]


# --- Creating and listing sprints ----------------------------------------------


def test_create_and_list_sprint(client, clean_db):
    pid = make_project()
    r = client.post(
        f"/projects/{pid}/sprints",
        data={"name": "Sprint 1", "start_date": "2026-12-08", "end_date": "2026-12-21"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    page = client.get(f"/projects/{pid}/sprints")
    assert "Sprint 1" in page.text
    assert "planned" in page.text


@pytest.mark.parametrize(
    ("form", "message"),
    [
        ({"name": "  "}, "Name"),
        ({"name": "x" * 121}, "too long"),
        ({"name": "S", "start_date": "2026-12-21", "end_date": "2026-12-08"}, "end date"),
        ({"name": "S", "start_date": "21.12.2026"}, "Dates"),
    ],
)
def test_invalid_sprint_is_rejected(client, clean_db, form, message):
    pid = make_project()
    r = client.post(f"/projects/{pid}/sprints", data=form, follow_redirects=False)
    assert r.status_code == 303
    assert "error=" in r.headers["location"]
    assert quote(message) in r.headers["location"]
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM sprints").fetchone()["n"] == 0


def test_unknown_project_and_sprint_return_404(client, clean_db):
    assert client.get("/projects/999/sprints").status_code == 404
    assert client.get("/sprints/999").status_code == 404


def test_sprint_pages_need_a_database(client, no_db):
    assert client.get("/projects/1/sprints").status_code == 503


# --- Requirements in a sprint ---------------------------------------------------


def test_add_and_remove_requirement(client, clean_db):
    pid = make_project()
    rid = make_requirement(pid)
    sid = make_sprint(client, pid)

    client.post(f"/sprints/{sid}/requirements", data={"requirement_id": rid})
    assert sprint_requirement_ids(sid) == [rid]
    assert "Daily limit 50,000 TL" in client.get(f"/sprints/{sid}").text

    client.post(f"/sprints/{sid}/requirements", data={"requirement_id": rid})  # second time: no duplicate
    assert sprint_requirement_ids(sid) == [rid]

    client.post(f"/sprints/{sid}/requirements/{rid}/remove")
    assert sprint_requirement_ids(sid) == []


def test_requirement_from_another_project_is_rejected(client, clean_db):
    pid = make_project("Project A")
    other_rid = make_requirement(make_project("Project B"))
    sid = make_sprint(client, pid)

    r = client.post(
        f"/sprints/{sid}/requirements", data={"requirement_id": other_rid}, follow_redirects=False
    )
    assert "error=" in r.headers["location"]
    assert sprint_requirement_ids(sid) == []


# --- States ---------------------------------------------------------------------


def test_state_moves_forward_and_stops_at_closed(client, clean_db):
    sid = make_sprint(client, make_project())
    assert sprint_state(sid) == "planned"

    client.post(f"/sprints/{sid}/state")
    assert sprint_state(sid) == "active"

    client.post(f"/sprints/{sid}/state")
    assert sprint_state(sid) == "closed"

    r = client.post(f"/sprints/{sid}/state", follow_redirects=False)
    assert "error=" in r.headers["location"]
    assert sprint_state(sid) == "closed"


def test_closed_sprint_cannot_be_changed(client, clean_db):
    pid = make_project()
    rid_in, rid_new = make_requirement(pid, "In sprint"), make_requirement(pid, "New one")
    sid = make_sprint(client, pid)
    client.post(f"/sprints/{sid}/requirements", data={"requirement_id": rid_in})
    client.post(f"/sprints/{sid}/state")
    client.post(f"/sprints/{sid}/state")  # now closed

    r = client.post(f"/sprints/{sid}/requirements", data={"requirement_id": rid_new}, follow_redirects=False)
    assert "error=" in r.headers["location"]
    r = client.post(f"/sprints/{sid}/requirements/{rid_in}/remove", follow_redirects=False)
    assert "error=" in r.headers["location"]
    assert sprint_requirement_ids(sid) == [rid_in]
