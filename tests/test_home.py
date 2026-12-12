"""Overview page (/) and the layout every page shares."""

from datetime import date

from app import db
from app.routers.home import days_left
from tests.factories import make_requirement, make_test, run


def make_sprint(project_id: int, name: str, state: str, sprint_end: date | None = None) -> int:
    with db.connect() as conn:
        return conn.execute(
            "INSERT INTO sprints (project_id, name, state, end_date) VALUES (%s, %s, %s, %s) RETURNING id",
            (project_id, name, state, sprint_end),
        ).fetchone()["id"]


def add_to_sprint(sprint_id: int, requirement_id: int) -> None:
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO sprint_requirements (sprint_id, requirement_id) VALUES (%s, %s)",
            (sprint_id, requirement_id),
        )


# --- days_left (pure) ---------------------------------------------------------------


def test_days_left():
    today = date(2026, 12, 12)
    assert days_left(date(2026, 12, 21), today) == 9
    assert days_left(date(2026, 12, 12), today) == 0
    assert days_left(date(2026, 12, 10), today) == -2
    assert days_left(None, today) is None


# --- the overview page ----------------------------------------------------------------


def test_overview_counts_leave_out_archived_projects(client, project_id):
    covered = make_requirement(project_id, "Daily limit")
    make_requirement(project_id, "Export statement")  # no test: counted as untested
    test_id = make_test(project_id, steps=2, requirement_id=covered)
    run(test_id, "passed", "passed")

    with db.connect() as conn:
        archived = conn.execute(
            "INSERT INTO projects (name, archived) VALUES ('Old project', TRUE) RETURNING id"
        ).fetchone()["id"]
    make_requirement(archived, "Requirement of an archived project")

    page = client.get("/")
    assert page.status_code == 200
    text = page.text
    assert "<b>1</b><span>Projects</span>" in text
    assert "<b>2</b><span>Requirements</span>" in text
    assert "<b>1</b><span>Test cases</span>" in text
    assert "<b>1</b><span>Test runs</span>" in text
    assert "<b>1</b><span>Requirements without tests</span>" in text
    assert "connected" in text


def test_overview_shows_active_sprints_with_their_progress(client, project_id):
    verified = make_requirement(project_id, "IBAN validation")
    failed = make_requirement(project_id, "Daily limit")
    ok_test = make_test(project_id, steps=1, requirement_id=verified)
    run(ok_test, "passed")
    bad_test = make_test(project_id, steps=1, requirement_id=failed)
    run(bad_test, "failed")

    active = make_sprint(project_id, "Sprint 1", "active")
    add_to_sprint(active, verified)
    add_to_sprint(active, failed)
    make_sprint(project_id, "Sprint 2", "planned")

    text = client.get("/").text
    assert "Sprint 1" in text
    assert "Sprint 2" not in text  # only active sprints are shown
    assert "50%" in text
    assert "1 verified" in text
    assert "1 failed" in text
    assert f'href="/sprints/{active}/board"' in text


def test_overview_without_an_active_sprint(client, project_id):
    make_sprint(project_id, "Sprint 1", "planned")
    assert "No sprint is active right now" in client.get("/").text


def test_sprint_of_an_archived_project_is_not_shown(client, clean_db):
    with db.connect() as conn:
        archived = conn.execute(
            "INSERT INTO projects (name, archived) VALUES ('Old project', TRUE) RETURNING id"
        ).fetchone()["id"]
    make_sprint(archived, "Old sprint", "active")
    assert "Old sprint" not in client.get("/").text


# --- the shared layout -----------------------------------------------------------------


def test_every_page_has_the_pebble_layout(client, no_db):
    text = client.get("/").text
    assert "Pebble" in text
    assert 'id="theme-toggle"' in text
    assert 'href="/projects"' in text


def test_project_pages_show_the_project_menu(client, project_id):
    text = client.get(f"/projects/{project_id}/traceability").text
    for path in ("", "/requirements", "/tests", "/sprints", "/traceability"):
        assert f'href="/projects/{project_id}{path}"' in text
    assert f'<a href="/projects/{project_id}/traceability" class="on">' in text


def test_sprint_page_links_requirements_to_their_detail(client, project_id):
    requirement = make_requirement(project_id, "Daily limit")
    sprint = make_sprint(project_id, "Sprint 1", "active")
    add_to_sprint(sprint, requirement)
    assert f'<a href="/requirements/{requirement}">Daily limit</a>' in client.get(f"/sprints/{sprint}").text
    assert (
        f'<a href="/requirements/{requirement}">Daily limit</a>'
        in client.get(f"/sprints/{sprint}/board").text
    )
