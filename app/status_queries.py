"""Collect results from the database and turn them into statuses.

The rules themselves live in app/status.py (pure functions, no database).
This file only gathers the inputs those rules need:

  test_case_status(conn, test_case_id)
      -> the status of the test's LATEST run
  requirement_status_for(conn, requirement_id)
      -> the status of a requirement, from the statuses of its linked tests

Both take an open connection, so a page that shows many statuses can reuse one:

    with db.connect() as conn:
        status = requirement_status_for(conn, requirement_id)

Decisions (also in PRODUCT.md):
  - Only the latest run of a test counts; older runs are history.
  - A test that has never run is "not_run".
  - A step without a result in the latest run counts as "not_run"
    (this also covers steps added after that run).
"""

from app.status import RequirementStatus, TestStatus, requirement_status, test_status


def latest_run_id(conn, test_case_id: int) -> int | None:
    row = conn.execute(
        "SELECT id FROM test_runs WHERE test_case_id = %s ORDER BY created_at DESC, id DESC LIMIT 1",
        (test_case_id,),
    ).fetchone()
    return row["id"] if row else None


def test_case_status(conn, test_case_id: int) -> TestStatus:
    run_id = latest_run_id(conn, test_case_id)
    if run_id is None:
        return TestStatus.NOT_RUN

    # One row per step of the test, in order. LEFT JOIN keeps steps that have
    # no result in this run; COALESCE turns their missing result into "not_run".
    rows = conn.execute(
        """
        SELECT COALESCE(sr.result, 'not_run') AS result
        FROM test_steps ts
        LEFT JOIN step_results sr ON sr.test_step_id = ts.id AND sr.test_run_id = %s
        WHERE ts.test_case_id = %s
        ORDER BY ts.position
        """,
        (run_id, test_case_id),
    ).fetchall()
    return test_status(row["result"] for row in rows)


test_case_status.__test__ = False  # the name starts with "test_"; this is not a pytest test


def requirement_status_for(conn, requirement_id: int) -> RequirementStatus:
    rows = conn.execute(
        "SELECT test_case_id FROM test_case_requirements WHERE requirement_id = %s",
        (requirement_id,),
    ).fetchall()
    return requirement_status(test_case_status(conn, row["test_case_id"]) for row in rows)
