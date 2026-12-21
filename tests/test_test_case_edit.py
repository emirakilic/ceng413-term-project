"""Editing a test case's title and description (app/routers/test_cases.py)."""

from app import db
from tests.factories import make_test


def edit(browser, test_case_id: int, title: str, description: str = ""):
    return browser.post(
        f"/tests/{test_case_id}/edit",
        data={"title": title, "description": description},
        follow_redirects=False,
    )


def row_of(test_case_id: int) -> dict:
    with db.connect() as conn:
        return conn.execute(
            "SELECT title, description FROM test_cases WHERE id = %s", (test_case_id,)
        ).fetchone()


def audit_rows(test_case_id: int) -> list[dict]:
    with db.connect() as conn:
        return conn.execute(
            "SELECT action, summary, old_value, new_value FROM audit_log"
            " WHERE entity_type = 'test_case' AND entity_id = %s ORDER BY id",
            (test_case_id,),
        ).fetchall()


def test_edit_page_shows_the_current_values(client, project_id):
    test_id = make_test(project_id)  # title "Limit test"
    page = client.get(f"/tests/{test_id}/edit")
    assert page.status_code == 200
    assert 'value="Limit test"' in page.text
    assert f'action="/tests/{test_id}/edit"' in page.text
    assert f'href="/tests/{test_id}">Cancel' in page.text


def test_title_and_description_change(client, project_id):
    test_id = make_test(project_id)
    r = edit(client, test_id, "  Daily limit is enforced  ", "Send more than 50,000 TL")
    assert r.status_code == 303
    assert r.headers["location"] == f"/tests/{test_id}"
    assert row_of(test_id) == {"title": "Daily limit is enforced", "description": "Send more than 50,000 TL"}
    page = client.get(f"/tests/{test_id}").text
    assert "Daily limit is enforced" in page
    assert "Send more than 50,000 TL" in page


def test_a_copied_test_can_be_renamed(client, project_id):
    original = make_test(project_id)
    r = client.post(f"/tests/{original}/copy", follow_redirects=False)
    copy_id = int(r.headers["location"].rsplit("/", 1)[1])
    assert row_of(copy_id)["title"] == "Copy of Limit test"
    edit(client, copy_id, "Limit test on the weekend")
    assert row_of(copy_id)["title"] == "Limit test on the weekend"
    assert row_of(original)["title"] == "Limit test"


def test_empty_title_is_refused(client, project_id):
    test_id = make_test(project_id)
    r = edit(client, test_id, "   ")
    assert r.headers["location"] == f"/tests/{test_id}/edit?error=Title+is+required"
    assert row_of(test_id)["title"] == "Limit test"
    page = client.get(r.headers["location"]).text
    assert 'role="alert"' in page and "Title is required" in page


def test_title_over_120_characters_is_refused(client, project_id):
    test_id = make_test(project_id)
    r = edit(client, test_id, "x" * 121)
    assert "too+long" in r.headers["location"]
    assert row_of(test_id)["title"] == "Limit test"
    edit(client, test_id, "y" * 120)  # exactly the limit is fine
    assert row_of(test_id)["title"] == "y" * 120


def test_missing_test_is_404(client, project_id):
    assert client.get("/tests/999/edit").status_code == 404
    assert edit(client, 999, "New title").status_code == 404


def test_viewer_cannot_edit_but_qa_and_analyst_can(client_as, project_id):
    test_id = make_test(project_id)
    r = edit(client_as("viewer"), test_id, "Viewer title")
    assert r.status_code == 403
    assert "Not allowed" in r.text
    assert row_of(test_id)["title"] == "Limit test"

    edit(client_as("qa"), test_id, "QA title")
    assert row_of(test_id)["title"] == "QA title"
    edit(client_as("analyst"), test_id, "Analyst title")
    assert row_of(test_id)["title"] == "Analyst title"


def test_a_change_is_logged_once_with_old_and_new_values(client, project_id):
    test_id = make_test(project_id)
    edit(client, test_id, "New title", "New description")
    rows = audit_rows(test_id)
    assert len(rows) == 1
    assert rows[0]["action"] == "change"
    assert rows[0]["summary"] == "Changed test New title"
    assert rows[0]["old_value"] == "Limit test — "
    assert rows[0]["new_value"] == "New title — New description"

    r = edit(client, test_id, "New title", "New description")  # the same values again
    assert r.headers["location"] == f"/tests/{test_id}"
    assert len(audit_rows(test_id)) == 1


def test_title_with_html_is_shown_as_text(client, project_id):
    test_id = make_test(project_id)
    edit(client, test_id, "<b>x</b>")
    page = client.get(f"/tests/{test_id}").text
    assert "&lt;b&gt;x&lt;/b&gt;" in page
    assert "<b>x</b>" not in page


def test_detail_page_links_to_edit(client, project_id):
    test_id = make_test(project_id)
    page = client.get(f"/tests/{test_id}").text
    assert f'href="/tests/{test_id}/edit"' in page
    assert "Edit test" in page
