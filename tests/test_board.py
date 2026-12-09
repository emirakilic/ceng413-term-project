"""Tests for the sprint board and the test history (app/routers/board.py)."""

from app import db
from app.routers.board import board_columns, summary
from app.status import RequirementStatus
from app.status_queries import linked_tests
from tests.factories import make_requirement, make_test, run

# --- Pure helpers ---------------------------------------------------------------------


def reqs(*statuses):
    return [{"title": f"R{i}", "status": RequirementStatus(s)} for i, s in enumerate(statuses)]


def test_board_columns_group_by_status_in_fixed_order():
    columns = board_columns(reqs("verified", "failed", "no_tests", "failed"))
    assert [c["label"] for c in columns] == ["Failed", "Waiting for tests", "No tests", "Verified"]
    assert [len(c["items"]) for c in columns] == [2, 0, 1, 1]


def test_summary_counts_and_percent():
    s = summary(reqs("verified", "verified", "failed", "waiting_for_tests"))
    assert s["total"] == 4
    assert s["counts"] == {"failed": 1, "waiting_for_tests": 1, "no_tests": 0, "verified": 2}
    assert s["verified_percent"] == 50


def test_summary_of_empty_sprint():
    assert summary([]) == {
        "total": 0,
        "counts": {"failed": 0, "waiting_for_tests": 0, "no_tests": 0, "verified": 0},
        "verified_percent": 0,
    }


# --- Helpers that build a sprint ----------------------------------------------------------


def make_sprint_with(client, project_id: int, *requirement_ids: int) -> int:
    client.post(f"/projects/{project_id}/sprints", data={"name": "Sprint 1"})
    with db.connect() as conn:
        sprint_id = conn.execute("SELECT id FROM sprints ORDER BY id DESC LIMIT 1").fetchone()["id"]
    for rid in requirement_ids:
        client.post(f"/sprints/{sprint_id}/requirements", data={"requirement_id": rid})
    return sprint_id


def column_of(page_text: str, requirement_title: str) -> str:
    """Which column heading comes last before the requirement's title on the page."""
    position = page_text.index(requirement_title)
    headings = ["Failed", "Waiting for tests", "No tests", "Verified"]
    found = {h: page_text.rfind(f"<h2>{h} ", 0, position) for h in headings}
    return max(found, key=found.get)


# --- Board page -------------------------------------------------------------------------------


def test_board_puts_each_requirement_in_its_column(client, project_id):
    verified = make_requirement(project_id, "Verified requirement")
    failed = make_requirement(project_id, "Failed requirement")
    untested = make_requirement(project_id, "Untested requirement")
    waiting = make_requirement(project_id, "Waiting requirement")
    run(make_test(project_id, requirement_id=verified), "passed", "passed", "passed")
    run(make_test(project_id, requirement_id=failed), "passed", "failed")
    make_test(project_id, requirement_id=waiting)

    sprint_id = make_sprint_with(client, project_id, verified, failed, untested, waiting)
    page = client.get(f"/sprints/{sprint_id}/board")
    assert page.status_code == 200
    assert column_of(page.text, "Verified requirement") == "Verified"
    assert column_of(page.text, "Failed requirement") == "Failed"
    assert column_of(page.text, "Untested requirement") == "No tests"
    assert column_of(page.text, "Waiting requirement") == "Waiting for tests"
    assert "25% verified" in page.text


def test_a_new_failed_run_moves_the_card_to_failed(client, project_id):
    req = make_requirement(project_id, "Daily limit")
    tc = make_test(project_id, requirement_id=req)
    run(tc, "passed", "passed", "passed")
    sprint_id = make_sprint_with(client, project_id, req)
    assert column_of(client.get(f"/sprints/{sprint_id}/board").text, "Daily limit") == "Verified"

    run(tc, "passed", "failed", "passed")  # QA records a failed step
    assert column_of(client.get(f"/sprints/{sprint_id}/board").text, "Daily limit") == "Failed"


def test_board_card_links_to_test_history(client, project_id):
    req = make_requirement(project_id)
    tc = make_test(project_id, requirement_id=req)
    sprint_id = make_sprint_with(client, project_id, req)
    assert f'href="/tests/{tc}/history"' in client.get(f"/sprints/{sprint_id}/board").text


def test_empty_sprint_board(client, project_id):
    sprint_id = make_sprint_with(client, project_id)
    page = client.get(f"/sprints/{sprint_id}/board")
    assert "no requirements yet" in page.text


def test_board_errors(client, clean_db):
    assert client.get("/sprints/999/board").status_code == 404


def test_board_needs_a_database(client, no_db):
    assert client.get("/sprints/1/board").status_code == 503


# --- History page ---------------------------------------------------------------------------


def test_history_lists_runs_newest_first_with_status(client, project_id):
    tc = make_test(project_id)
    run(tc, "failed")
    run(tc, "passed", "passed", "passed")
    page = client.get(f"/tests/{tc}/history")
    assert page.status_code == 200
    assert page.text.index('class="badge passed"') < page.text.index('class="badge failed"')
    assert "(latest)" in page.text


def test_history_of_test_never_run(client, project_id):
    assert "has not been run yet" in client.get(f"/tests/{make_test(project_id)}/history").text


def test_history_errors(client, clean_db):
    assert client.get("/tests/999/history").status_code == 404


def test_history_needs_a_database(client, no_db):
    assert client.get("/tests/1/history").status_code == 503


# --- linked_tests helper ----------------------------------------------------------------------


def test_linked_tests_have_their_status(project_id):
    req = make_requirement(project_id)
    tc = make_test(project_id, requirement_id=req)
    run(tc, "failed")
    with db.connect() as conn:
        tests = linked_tests(conn, req)
    assert [(t["id"], t["status"]) for t in tests] == [(tc, "failed")]
