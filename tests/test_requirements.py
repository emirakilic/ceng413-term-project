import pytest

from app import db
from app.routers.projects import create_project


@pytest.fixture()
def project_and_epic(clean_db):
    project_id = create_project("Mobile banking", "Demo")
    with db.connect() as conn:
        epic = conn.execute(
            "INSERT INTO epics (project_id, title) VALUES (%s, %s) RETURNING id",
            (project_id, "Payments"),
        ).fetchone()
    return project_id, epic["id"]


def test_create_requirement_from_epic_detail(client, project_and_epic):
    project_id, epic_id = project_and_epic
    epic_url = f"/epics/{epic_id}"

    project_page = client.get(f"/projects/{project_id}")
    assert f'href="{epic_url}"' in project_page.text

    response = client.post(
        f"{epic_url}/requirements",
        data={
            "title": "Show receipt",
            "description": "Show a receipt after payment",
            "acceptance_criteria": "A successful payment displays a receipt number",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == epic_url

    page = client.get(epic_url)
    assert page.status_code == 200
    assert "Show receipt" in page.text
    assert "Show a receipt after payment" in page.text
    assert "A successful payment displays a receipt number" in page.text


@pytest.mark.parametrize(
    ("title", "message"), [("   ", "Title is required"), ("x" * 121, "Title is too long")]
)
def test_invalid_requirement_title_is_rejected(client, project_and_epic, title, message):
    _, epic_id = project_and_epic
    response = client.post(
        f"/epics/{epic_id}/requirements",
        data={"title": title},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert message in client.get(response.headers["location"]).text

    with db.connect() as conn:
        row = conn.execute(
            "SELECT count(*) AS total FROM requirements WHERE epic_id = %s",
            (epic_id,),
        ).fetchone()
    assert row["total"] == 0


def test_missing_epic_returns_404(client, clean_db):
    assert client.get("/epics/1").status_code == 404
    response = client.post("/epics/1/requirements", data={"title": "Show receipt"})
    assert response.status_code == 404


def test_html_in_requirement_title_is_escaped(client, project_and_epic):
    _, epic_id = project_and_epic
    epic_url = f"/epics/{epic_id}"
    title = "<strong>Show receipt</strong>"

    response = client.post(
        f"{epic_url}/requirements",
        data={"title": title},
        follow_redirects=False,
    )
    assert response.status_code == 303

    page = client.get(epic_url)
    assert page.status_code == 200
    assert "&lt;strong&gt;Show receipt&lt;/strong&gt;" in page.text
    assert title not in page.text
