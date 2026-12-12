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


def test_requirement_detail_shows_linked_test_and_status(client, project_and_epic):
    project_id, epic_id = project_and_epic

    with db.connect() as conn:
        requirement_id = conn.execute(
            "INSERT INTO requirements (epic_id, title, acceptance_criteria) VALUES (%s, %s, %s) RETURNING id",
            (epic_id, "Show receipt", "A receipt number is displayed"),
        ).fetchone()["id"]
        test_id = conn.execute(
            "INSERT INTO test_cases (project_id, title) VALUES (%s, %s) RETURNING id",
            (project_id, "Check receipt number"),
        ).fetchone()["id"]
        conn.execute(
            "INSERT INTO test_case_requirements (test_case_id, requirement_id) VALUES (%s, %s)",
            (test_id, requirement_id),
        )

    detail_url = f"/requirements/{requirement_id}"
    epic_page = client.get(f"/epics/{epic_id}")
    assert f'href="{detail_url}"' in epic_page.text

    page = client.get(detail_url)
    assert page.status_code == 200
    assert "A receipt number is displayed" in page.text
    assert "Check receipt number" in page.text
    assert 'class="badge waiting_for_tests"' in page.text
    assert 'class="badge not_run"' in page.text


def test_requirement_detail_returns_404_for_missing_requirement(client, clean_db):
    response = client.get("/requirements/1")
    assert response.status_code == 404


def test_requirement_detail_returns_503_without_database(client, no_db):
    response = client.get("/requirements/1")
    assert response.status_code == 503


def test_requirement_edit_prefills_form_and_saves_changes(client, project_and_epic):
    _, epic_id = project_and_epic
    with db.connect() as conn:
        original = conn.execute(
            "INSERT INTO requirements (epic_id, title, description, acceptance_criteria) "
            "VALUES (%s, %s, %s, %s) RETURNING id, updated_at",
            (epic_id, "Old title", "Old description", "Old criteria"),
        ).fetchone()

    detail_url = f"/requirements/{original['id']}"
    edit_url = f"{detail_url}/edit"
    assert f'href="{edit_url}"' in client.get(detail_url).text

    form = client.get(edit_url)
    assert form.status_code == 200
    assert 'value="Old title"' in form.text
    assert "Old description</textarea>" in form.text
    assert "Old criteria</textarea>" in form.text

    response = client.post(
        edit_url,
        data={
            "title": "New title",
            "description": "New description",
            "acceptance_criteria": "New criteria",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == detail_url

    page = client.get(detail_url)
    assert page.status_code == 200
    assert "New title" in page.text
    assert "New description" in page.text
    assert "New criteria" in page.text

    with db.connect() as conn:
        updated = conn.execute(
            "SELECT updated_at FROM requirements WHERE id = %s",
            (original["id"],),
        ).fetchone()
    assert updated["updated_at"] > original["updated_at"]


@pytest.mark.parametrize(
    ("title", "message"),
    [
        ("   ", "Title is required"),
        ("x" * 121, "Title is too long"),
    ],
)
def test_requirement_edit_rejects_invalid_title(client, project_and_epic, title, message):
    _, epic_id = project_and_epic
    with db.connect() as conn:
        requirement_id = conn.execute(
            "INSERT INTO requirements (epic_id, title) VALUES (%s, %s) RETURNING id",
            (epic_id, "Old title"),
        ).fetchone()["id"]

    edit_url = f"/requirements/{requirement_id}/edit"
    response = client.post(
        edit_url,
        data={"title": title},
        follow_redirects=False,
    )

    assert response.status_code == 303
    form = client.get(response.headers["location"])
    assert form.status_code == 200
    assert message in form.text
    assert 'value="Old title"' in form.text


def test_requirement_edit_returns_404_for_missing_requirement(client, clean_db):
    edit_url = "/requirements/1/edit"
    assert client.get(edit_url).status_code == 404
    assert client.post(edit_url, data={"title": "New title"}).status_code == 404


def test_requirement_edit_returns_503_without_database(client, no_db):
    edit_url = "/requirements/1/edit"
    assert client.get(edit_url).status_code == 503
    assert client.post(edit_url, data={"title": "New title"}).status_code == 503


def test_create_requirement_returns_503_without_database(client, no_db):
    response = client.post("/epics/1/requirements", data={"title": "Show receipt"})
    assert response.status_code == 503


def test_project_requirements_filters_by_title_and_epic(client, project_and_epic):
    project_id, epic_id = project_and_epic
    other_project_id = create_project("Other project", "")

    with db.connect() as conn:
        second_epic_id = conn.execute(
            "INSERT INTO epics (project_id, title) VALUES (%s, %s) RETURNING id",
            (project_id, "Refunds"),
        ).fetchone()["id"]
        foreign_epic_id = conn.execute(
            "INSERT INTO epics (project_id, title) VALUES (%s, %s) RETURNING id",
            (other_project_id, "Other payments"),
        ).fetchone()["id"]
        for requirement_epic_id, title in (
            (epic_id, "Show receipt"),
            (epic_id, "Check balance"),
            (second_epic_id, "Refund receipt"),
            (foreign_epic_id, "External receipt"),
        ):
            conn.execute(
                "INSERT INTO requirements (epic_id, title) VALUES (%s, %s)",
                (requirement_epic_id, title),
            )

    url = f"/projects/{project_id}/requirements"
    project_page = client.get(f"/projects/{project_id}")
    assert f'<a href="{url}">All requirements</a>' in project_page.text

    unfiltered = client.get(url)
    assert unfiltered.status_code == 200
    assert "Show receipt" in unfiltered.text
    assert "Check balance" in unfiltered.text
    assert "Refund receipt" in unfiltered.text
    assert "External receipt" not in unfiltered.text
    assert unfiltered.text.count('class="badge no_tests"') == 3

    rows = unfiltered.text.split("<tbody>")[1].split("</tbody>")[0].split("</tr>")
    for title in ("Show receipt", "Check balance", "Refund receipt"):
        row = next(row for row in rows if title in row)
        assert '<td><span class="badge no_tests">' in row

    epic_only = client.get(url, params={"epic_id": epic_id})
    assert epic_only.status_code == 200
    assert "Show receipt" in epic_only.text
    assert "Check balance" in epic_only.text
    assert "Refund receipt" not in epic_only.text
    assert f'value="{epic_id}" selected' in epic_only.text
    all_epics = client.get(url, params={"epic_id": "", "q": "RECEIPT"})
    assert all_epics.status_code == 200
    assert "Show receipt" in all_epics.text
    assert "Refund receipt" in all_epics.text
    assert "Check balance" not in all_epics.text
    assert "External receipt" not in all_epics.text

    one_epic = client.get(url, params={"epic_id": epic_id, "q": "RECEIPT"})
    assert one_epic.status_code == 200
    assert "Show receipt" in one_epic.text
    assert "Refund receipt" not in one_epic.text
    assert "Check balance" not in one_epic.text
    assert "External receipt" not in one_epic.text
    foreign_epic = client.get(url, params={"epic_id": foreign_epic_id})
    assert foreign_epic.status_code == 200
    assert "No requirements match" in foreign_epic.text
    assert "External receipt" not in foreign_epic.text

    no_match = client.get(url, params={"q": "nonexistent title"})
    assert no_match.status_code == 200
    assert "No requirements match" in no_match.text

    percent_search = client.get(url, params={"q": "%receipt"})
    assert percent_search.status_code == 200
    assert "No requirements match" in percent_search.text
    assert "External receipt" not in percent_search.text

    apostrophe_search = client.get(url, params={"q": "customer's receipt"})
    assert apostrophe_search.status_code == 200
    assert "No requirements match" in apostrophe_search.text


def test_project_requirements_literal_search(client, project_and_epic):
    project_id, epic_id = project_and_epic
    titles = ("Tax 5%receipt", "Tax A_receipt", "Tax B!receipt", "Tax C receipt")
    with db.connect() as conn:
        for title in titles:
            conn.execute(
                "INSERT INTO requirements (epic_id, title) VALUES (%s, %s)",
                (epic_id, title),
            )

    for query, expected in (("%", titles[0]), ("%receipt", titles[0]), ("_", titles[1]), ("!", titles[2])):
        response = client.get(f"/projects/{project_id}/requirements", params={"q": query})
        assert response.status_code == 200
        assert [title for title in titles if title in response.text] == [expected]


def test_project_requirements_rejects_invalid_epic_filter(client, project_and_epic):
    project_id, _ = project_and_epic
    response = client.get(
        f"/projects/{project_id}/requirements",
        params={"epic_id": "abc"},
    )
    assert response.status_code == 422


def test_project_requirements_returns_404_for_missing_project(client, clean_db):
    response = client.get("/projects/1/requirements")
    assert response.status_code == 404


def test_project_requirements_returns_503_without_database(client, no_db):
    response = client.get("/projects/1/requirements")
    assert response.status_code == 503
