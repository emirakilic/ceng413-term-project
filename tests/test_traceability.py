"""Traceability matrix: /projects/{id}/traceability and the helpers behind it."""

from app import db
from app.routers.traceability import matrix_summary
from app.status_queries import latest_step_counts
from tests.factories import add_step, make_requirement, make_test, run


def rename_test(test_case_id: int, title: str) -> None:
    with db.connect() as conn:
        conn.execute("UPDATE test_cases SET title = %s WHERE id = %s", (title, test_case_id))


def make_project(name: str) -> int:
    with db.connect() as conn:
        return conn.execute("INSERT INTO projects (name) VALUES (%s) RETURNING id", (name,)).fetchone()["id"]


# --- matrix_summary (pure) --------------------------------------------------------


def test_summary_of_an_empty_project_is_all_zero():
    summary = matrix_summary([])
    assert summary["total"] == 0
    assert summary["coverage_percent"] == 0
    assert summary["uncovered"] == 0


def test_summary_counts_coverage_and_statuses():
    rows = [
        {"status": "verified"},
        {"status": "failed"},
        {"status": "no_tests"},
        {"status": "waiting_for_tests"},
    ]
    summary = matrix_summary(rows)
    assert summary["total"] == 4
    assert summary["covered"] == 3
    assert summary["uncovered"] == 1
    assert summary["coverage_percent"] == 75
    assert summary["counts"] == {"verified": 1, "failed": 1, "waiting_for_tests": 1, "no_tests": 1}


# --- latest_step_counts -------------------------------------------------------------


def test_step_counts_of_a_test_that_never_ran(project_id):
    test_id = make_test(project_id, steps=3)
    with db.connect() as conn:
        assert latest_step_counts(conn, test_id) == {"passed": 0, "failed": 0, "not_run": 3, "total": 3}


def test_step_counts_use_only_the_latest_run(project_id):
    test_id = make_test(project_id, steps=3)
    run(test_id, "failed", "failed", "failed")
    run(test_id, "passed", "failed")  # third step left empty
    with db.connect() as conn:
        assert latest_step_counts(conn, test_id) == {"passed": 1, "failed": 1, "not_run": 1, "total": 3}


def test_step_added_after_the_run_counts_as_not_run(project_id):
    test_id = make_test(project_id, steps=2)
    run(test_id, "passed", "passed")
    add_step(test_id)
    with db.connect() as conn:
        assert latest_step_counts(conn, test_id) == {"passed": 2, "failed": 0, "not_run": 1, "total": 3}


# --- the page -------------------------------------------------------------------------


def test_matrix_shows_every_requirement_with_its_tests_and_status(client, project_id):
    limit = make_requirement(project_id, "Daily limit 50,000 TL")
    iban = make_requirement(project_id, "IBAN validation")
    export = make_requirement(project_id, "Export statement")

    ok_test = make_test(project_id, steps=2, requirement_id=limit)
    rename_test(ok_test, "Limit ok")
    run(ok_test, "passed", "passed")
    over_test = make_test(project_id, steps=3, requirement_id=limit)
    rename_test(over_test, "Over the limit")
    run(over_test, "passed", "failed", "passed")

    iban_test = make_test(project_id, steps=2, requirement_id=iban)
    rename_test(iban_test, "Valid IBAN")
    run(iban_test, "passed", "passed")

    other_project = make_project("Other project")
    make_requirement(other_project, "Requirement of another project")

    page = client.get(f"/projects/{project_id}/traceability")
    assert page.status_code == 200
    text = page.text

    # every requirement of this project, none of the other project
    assert "Daily limit 50,000 TL" in text
    assert "IBAN validation" in text
    assert "Export statement" in text
    assert "Requirement of another project" not in text

    # links along the chain
    assert f'href="/requirements/{limit}"' in text
    assert f'href="/tests/{over_test}"' in text

    # step level: how many steps of the latest run passed
    assert "2/2 steps passed" in text
    assert "2/3 steps passed, 1 failed" in text

    # one requirement has no test: flagged once
    assert text.count("No test covers this requirement") == 1
    assert f'href="/requirements/{export}"' in text

    # summary: 2 of 3 requirements have tests
    assert "67% covered" in text
    assert "2 of 3 requirements have at least one test" in text

    # each requirement row carries its own status badge
    rows = text.split("<tbody>")[1].split("</tbody>")[0].split("</tr>")
    expected = {
        "Daily limit 50,000 TL": "failed",
        "IBAN validation": "verified",
        "Export statement": "no_tests",
    }
    for title, status in expected.items():
        row = next(r for r in rows if title in r)
        assert f'<td><span class="badge {status}">' in row


def test_a_new_run_changes_the_matrix(client, project_id):
    requirement = make_requirement(project_id, "Daily limit")
    test_id = make_test(project_id, steps=2, requirement_id=requirement)
    url = f"/projects/{project_id}/traceability"

    assert '<td><span class="badge waiting_for_tests">' in client.get(url).text

    run(test_id, "passed", "failed")
    assert '<td><span class="badge failed">' in client.get(url).text

    run(test_id, "passed", "passed")
    assert '<td><span class="badge verified">' in client.get(url).text


def test_project_without_requirements(client, project_id):
    page = client.get(f"/projects/{project_id}/traceability")
    assert page.status_code == 200
    assert "This project has no requirements yet" in page.text
    assert "0% covered" in page.text


def test_project_page_links_to_the_matrix(client, project_id):
    page = client.get(f"/projects/{project_id}")
    assert f'href="/projects/{project_id}/traceability"' in page.text


def test_html_in_titles_is_escaped(client, project_id):
    make_requirement(project_id, "<script>alert(1)</script>")
    page = client.get(f"/projects/{project_id}/traceability")
    assert "<script>alert(1)</script>" not in page.text
    assert "&lt;script&gt;" in page.text


def test_unknown_project_returns_404(client, clean_db):
    assert client.get("/projects/1/traceability").status_code == 404


def test_returns_503_without_database(client, no_db):
    assert client.get("/projects/1/traceability").status_code == 503


def test_summary_wording_for_a_single_requirement(client, project_id):
    make_requirement(project_id, "Daily limit")
    assert (
        "0 of 1 requirement has at least one test" in client.get(f"/projects/{project_id}/traceability").text
    )
