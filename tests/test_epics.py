import pytest

from app import db
from app.routers.projects import create_project


def test_create_epic_shows_it_on_project_detail(client, clean_db):
    project_id = create_project("Mobile banking", "Demo")
    detail_url = f"/projects/{project_id}"
    response = client.post(
        f"{detail_url}/epics",
        data={"title": "Payments", "description": "Card payments", "priority": "high"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == detail_url
    page = client.get(detail_url)
    assert page.status_code == 200
    assert "Payments" in page.text
    assert ">high</span>" in page.text

    with db.connect() as conn:
        epic = conn.execute("SELECT description FROM epics WHERE project_id = %s", (project_id,)).fetchone()
    assert epic["description"] == "Card payments"


@pytest.mark.parametrize(
    ("title", "priority", "message"),
    [
        ("   ", "medium", "Title is required"),
        ("Payments", "urgent", "Invalid priority"),
        ("x" * 121, "medium", "Title is too long"),
    ],
)
def test_invalid_epic_is_not_saved(client, clean_db, title, priority, message):
    project_id = create_project("Mobile banking", "Demo")
    response = client.post(
        f"/projects/{project_id}/epics",
        data={"title": title, "priority": priority},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert message in client.get(response.headers["location"]).text
    with db.connect() as conn:
        count = conn.execute(
            "SELECT count(*) AS total FROM epics WHERE project_id = %s", (project_id,)
        ).fetchone()
    assert count["total"] == 0


def test_html_in_epic_title_is_escaped(client, clean_db):
    project_id = create_project("Mobile banking", "Demo")
    title = "<strong>Payments</strong>"

    response = client.post(
        f"/projects/{project_id}/epics",
        data={"title": title, "priority": "medium"},
        follow_redirects=False,
    )
    assert response.status_code == 303

    page = client.get(f"/projects/{project_id}")
    assert page.status_code == 200
    assert "&lt;strong&gt;Payments&lt;/strong&gt;" in page.text
    assert title not in page.text


def test_epic_edit_prefills_form_and_saves_changes(client, clean_db):
    project_id = create_project("Mobile banking", "Demo")
    with db.connect() as conn:
        epic_id = conn.execute(
            "INSERT INTO epics (project_id, title, description, priority) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            (project_id, "Old title", "Old description", "low"),
        ).fetchone()["id"]

    detail_url = f"/epics/{epic_id}"
    edit_url = f"{detail_url}/edit"
    assert f'href="{edit_url}"' in client.get(detail_url).text

    form = client.get(edit_url)
    assert form.status_code == 200
    assert 'value="Old title"' in form.text
    assert "Old description</textarea>" in form.text
    assert 'value="low" selected' in form.text

    response = client.post(
        edit_url,
        data={"title": "New title", "description": "New description", "priority": "high"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == detail_url

    detail = client.get(detail_url)
    assert detail.status_code == 200
    assert "New title" in detail.text
    assert "New description" in detail.text

    project = client.get(f"/projects/{project_id}")
    assert "New title" in project.text
    assert ">high</span>" in project.text


@pytest.mark.parametrize(
    ("title", "priority", "message"),
    [
        ("   ", "medium", "Title is required"),
        ("x" * 121, "medium", "Title is too long"),
        ("New title", "urgent", "Invalid priority"),
    ],
)
def test_epic_edit_rejects_invalid_input(client, clean_db, title, priority, message):
    project_id = create_project("Mobile banking", "Demo")
    with db.connect() as conn:
        epic_id = conn.execute(
            "INSERT INTO epics (project_id, title, priority) VALUES (%s, %s, %s) RETURNING id",
            (project_id, "Old title", "low"),
        ).fetchone()["id"]

    response = client.post(
        f"/epics/{epic_id}/edit",
        data={"title": title, "priority": priority},
        follow_redirects=False,
    )

    assert response.status_code == 303
    form = client.get(response.headers["location"])
    assert form.status_code == 200
    assert message in form.text
    assert 'value="Old title"' in form.text
    assert 'value="low" selected' in form.text


def test_epic_edit_returns_404_for_missing_epic(client, clean_db):
    edit_url = "/epics/1/edit"
    assert client.get(edit_url).status_code == 404
    assert client.post(edit_url, data={"title": "New title", "priority": "high"}).status_code == 404


def test_epic_edit_returns_503_without_database(client, no_db):
    edit_url = "/epics/1/edit"
    assert client.get(edit_url).status_code == 503
    assert client.post(edit_url, data={"title": "New title", "priority": "high"}).status_code == 503


def test_epic_create_returns_404_for_missing_project(client, clean_db):
    response = client.post("/projects/1/epics", data={"title": "Payments"})
    assert response.status_code == 404


def test_epic_create_returns_503_without_database(client, no_db):
    response = client.post("/projects/1/epics", data={"title": "Payments"})
    assert response.status_code == 503
