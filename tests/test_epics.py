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
