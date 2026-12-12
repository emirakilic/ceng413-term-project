from app import db
from app.routers.test_cases import status_summary
from tests.factories import make_test, run


def make_project(name: str = "Mobile banking") -> int:
    """Insert a project directly in the database and return its id."""
    with db.connect() as conn:
        return conn.execute(
            "INSERT INTO projects (name) VALUES (%s) RETURNING id",
            (name,),
        ).fetchone()["id"]


def count_test_cases() -> int:
    with db.connect() as conn:
        return conn.execute("SELECT count(*) AS n FROM test_cases").fetchone()["n"]


def test_test_cases_page_without_database(client, no_db):
    r = client.get("/projects/1/tests")
    assert r.status_code == 200
    assert "not configured" in r.text


def test_create_without_database(client, no_db):
    assert client.post("/projects/1/tests", data={"title": "x"}).status_code == 503


def test_projects_list_links_to_tests(client, clean_db):
    project_id = make_project()
    page = client.get("/projects")
    assert f'href="/projects/{project_id}/tests"' in page.text


def test_create_and_list_test_case(client, clean_db):
    project_id = make_project()
    r = client.post(
        f"/projects/{project_id}/tests",
        data={"title": "Login with wrong password", "description": "Shows an error"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert r.headers["location"] == f"/projects/{project_id}/tests"

    page = client.get(f"/projects/{project_id}/tests")
    assert "Login with wrong password" in page.text
    assert "Shows an error" in page.text


def test_only_tests_of_this_project_are_listed(client, clean_db):
    first = make_project("First")
    second = make_project("Second")
    client.post(f"/projects/{first}/tests", data={"title": "Test of first"})
    client.post(f"/projects/{second}/tests", data={"title": "Test of second"})

    page = client.get(f"/projects/{first}/tests")
    assert "Test of first" in page.text
    assert "Test of second" not in page.text


def test_empty_title_is_rejected(client, clean_db):
    project_id = make_project()
    r = client.post(f"/projects/{project_id}/tests", data={"title": "   "}, follow_redirects=False)
    assert r.status_code == 303
    assert "error=" in r.headers["location"]
    assert count_test_cases() == 0


def test_too_long_title_is_rejected(client, clean_db):
    project_id = make_project()
    r = client.post(f"/projects/{project_id}/tests", data={"title": "x" * 121}, follow_redirects=False)
    assert "error=" in r.headers["location"]
    assert count_test_cases() == 0


def test_unknown_project_returns_404(client, clean_db):
    assert client.get("/projects/999/tests").status_code == 404
    assert client.post("/projects/999/tests", data={"title": "Lost test"}).status_code == 404
    assert count_test_cases() == 0


def test_html_in_title_is_escaped(client, clean_db):
    project_id = make_project()
    client.post(f"/projects/{project_id}/tests", data={"title": "<script>alert(1)</script>"})
    page = client.get(f"/projects/{project_id}/tests")
    assert "<script>alert(1)</script>" not in page.text
    assert "&lt;script&gt;" in page.text


# --- status column and summary card (same style as the sprint board) ----------


def test_list_shows_status_and_summary(client, project_id):
    failed = make_test(project_id, steps=2)
    run(failed, "passed", "failed")
    passed = make_test(project_id, steps=1)
    run(passed, "passed")
    make_test(project_id, steps=1)  # never run

    page = client.get(f"/projects/{project_id}/tests").text
    assert "33% passed" in page  # 1 of 3 tests passed
    assert "1/2 passed, 1 failed" in page  # steps of the failed test
    assert '<td><span class="badge failed">failed</span></td>' in page
    assert '<td><span class="badge passed">passed</span></td>' in page
    assert '<td><span class="badge not_run">not run</span></td>' in page


def test_summary_counts_statuses():
    summary = status_summary(
        [{"status": "passed"}, {"status": "failed"}, {"status": "passed"}, {"status": "not_run"}]
    )
    assert summary["counts"] == {"passed": 2, "failed": 1, "not_run": 1}
    assert summary["total"] == 4
    assert summary["passed_percent"] == 50
    assert status_summary([])["passed_percent"] == 0  # no tests: no division by zero
