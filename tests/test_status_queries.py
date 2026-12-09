"""Tests for app/status_queries.py: statuses calculated from rows in the database.

The helpers below insert rows directly, because the test-case and run pages
(Baran's part) are not ready yet.
"""

import pytest

from app import db
from app.status import RequirementStatus, TestStatus
from app.status_queries import requirement_status_for, test_case_status

# --- Helpers that build data -----------------------------------------------------


@pytest.fixture()
def project_id(clean_db):
    with db.connect() as conn:
        return conn.execute("INSERT INTO projects (name) VALUES ('Mobile banking') RETURNING id").fetchone()[
            "id"
        ]


def make_requirement(project_id: int, title="Daily limit") -> int:
    with db.connect() as conn:
        epic_id = conn.execute(
            "INSERT INTO epics (project_id, title) VALUES (%s, 'Transfers') RETURNING id", (project_id,)
        ).fetchone()["id"]
        return conn.execute(
            "INSERT INTO requirements (epic_id, title) VALUES (%s, %s) RETURNING id", (epic_id, title)
        ).fetchone()["id"]


def make_test(project_id: int, steps: int = 3, requirement_id: int | None = None) -> int:
    """A test case with `steps` steps, optionally linked to a requirement."""
    with db.connect() as conn:
        tc = conn.execute(
            "INSERT INTO test_cases (project_id, title) VALUES (%s, 'Limit test') RETURNING id", (project_id,)
        ).fetchone()["id"]
        for position in range(1, steps + 1):
            conn.execute(
                "INSERT INTO test_steps (test_case_id, position, action) VALUES (%s, %s, 'do something')",
                (tc, position),
            )
        if requirement_id is not None:
            conn.execute(
                "INSERT INTO test_case_requirements (test_case_id, requirement_id) VALUES (%s, %s)",
                (tc, requirement_id),
            )
    return tc


def add_step(test_case_id: int) -> None:
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO test_steps (test_case_id, position, action) "
            "SELECT %s, coalesce(max(position), 0) + 1, 'new step' FROM test_steps WHERE test_case_id = %s",
            (test_case_id, test_case_id),
        )


def run(test_case_id: int, *results: str) -> None:
    """Record a run: results[i] is the result of step i+1. Fewer results = later steps not entered."""
    with db.connect() as conn:
        run_id = conn.execute(
            "INSERT INTO test_runs (test_case_id) VALUES (%s) RETURNING id", (test_case_id,)
        ).fetchone()["id"]
        steps = conn.execute(
            "SELECT id FROM test_steps WHERE test_case_id = %s ORDER BY position", (test_case_id,)
        ).fetchall()
        for step, result in zip(steps, results, strict=False):
            conn.execute(
                "INSERT INTO step_results (test_run_id, test_step_id, result) VALUES (%s, %s, %s)",
                (run_id, step["id"], result),
            )


def status_of_test(test_case_id: int) -> TestStatus:
    with db.connect() as conn:
        return test_case_status(conn, test_case_id)


def status_of_requirement(requirement_id: int) -> RequirementStatus:
    with db.connect() as conn:
        return requirement_status_for(conn, requirement_id)


# --- Test status ---------------------------------------------------------------------


def test_never_run_test_is_not_run(project_id):
    assert status_of_test(make_test(project_id)) is TestStatus.NOT_RUN


def test_all_steps_passed(project_id):
    tc = make_test(project_id)
    run(tc, "passed", "passed", "passed")
    assert status_of_test(tc) is TestStatus.PASSED


def test_one_failed_step_fails_the_test(project_id):
    tc = make_test(project_id)
    run(tc, "passed", "failed", "passed")
    assert status_of_test(tc) is TestStatus.FAILED


def test_step_without_result_is_not_run(project_id):
    tc = make_test(project_id)
    run(tc, "passed", "passed")  # step 3 has no result
    assert status_of_test(tc) is TestStatus.NOT_RUN


def test_latest_run_wins(project_id):
    tc = make_test(project_id)
    run(tc, "failed", "passed", "passed")
    run(tc, "passed", "passed", "passed")
    assert status_of_test(tc) is TestStatus.PASSED

    run(tc, "passed", "passed", "failed")
    assert status_of_test(tc) is TestStatus.FAILED


def test_step_added_after_the_run_makes_it_not_run(project_id):
    tc = make_test(project_id, steps=2)
    run(tc, "passed", "passed")
    add_step(tc)
    assert status_of_test(tc) is TestStatus.NOT_RUN


def test_test_without_steps_is_not_run(project_id):
    tc = make_test(project_id, steps=0)
    run(tc)
    assert status_of_test(tc) is TestStatus.NOT_RUN


# --- Requirement status ------------------------------------------------------------


def test_requirement_without_tests(project_id):
    assert status_of_requirement(make_requirement(project_id)) is RequirementStatus.NO_TESTS


def test_requirement_all_tests_passed_is_verified(project_id):
    req = make_requirement(project_id)
    for _ in range(2):
        run(make_test(project_id, requirement_id=req), "passed", "passed", "passed")
    assert status_of_requirement(req) is RequirementStatus.VERIFIED


def test_requirement_with_a_failed_test_is_failed(project_id):
    req = make_requirement(project_id)
    run(make_test(project_id, requirement_id=req), "passed", "passed", "passed")
    run(make_test(project_id, requirement_id=req), "failed")
    make_test(project_id, requirement_id=req)  # never run: failed still wins
    assert status_of_requirement(req) is RequirementStatus.FAILED


def test_requirement_with_a_test_not_run_is_waiting(project_id):
    req = make_requirement(project_id)
    run(make_test(project_id, requirement_id=req), "passed", "passed", "passed")
    make_test(project_id, requirement_id=req)
    assert status_of_requirement(req) is RequirementStatus.WAITING


def test_tests_of_other_requirements_do_not_count(project_id):
    req, other = make_requirement(project_id, "A"), make_requirement(project_id, "B")
    run(make_test(project_id, requirement_id=req), "passed", "passed", "passed")
    run(make_test(project_id, requirement_id=other), "failed")
    assert status_of_requirement(req) is RequirementStatus.VERIFIED


# --- Shown on the sprint page ------------------------------------------------------------


def test_sprint_page_shows_requirement_status(client, project_id):
    req = make_requirement(project_id)
    run(make_test(project_id, requirement_id=req), "passed", "failed")
    client.post(f"/projects/{project_id}/sprints", data={"name": "Sprint 1"})
    with db.connect() as conn:
        sprint_id = conn.execute("SELECT id FROM sprints").fetchone()["id"]
    client.post(f"/sprints/{sprint_id}/requirements", data={"requirement_id": req})

    page = client.get(f"/sprints/{sprint_id}")
    assert 'class="badge failed">failed</span>' in page.text
