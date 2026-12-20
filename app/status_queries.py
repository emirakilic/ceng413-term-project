"""Collect results from the database and turn them into statuses.

The rules themselves live in app/status.py (pure functions, no database).
This file only gathers the inputs those rules need:

  test_case_status(conn, test_case_id)
      -> the status of the test's latest COUNTED run (cancelled runs do not count)
  requirement_status_for(conn, requirement_id)
      -> the status of a requirement, from the statuses of its linked tests
  run_status(conn, test_case_id, run_id)
      -> the status of one particular run (the history page uses it)
  linked_tests(conn, requirement_id)
      -> the tests linked to a requirement, each with its status
  latest_step_counts(conn, test_case_id)
      -> how many steps passed / failed / were not run in the test's latest counted run
         (the traceability page shows it)
  run_history(conn, test_case_id)
      -> (started at, status) of every counted run, oldest first (sprint progress uses it)

Both take an open connection, so a page that shows many statuses can reuse one:

    with db.connect() as conn:
        status = requirement_status_for(conn, requirement_id)

Decisions (also in PRODUCT.md):
  - Only the latest run of a test counts; older runs are history.
  - A cancelled run never counts: the latest run that was NOT cancelled decides the status.
    latest_run_id still returns the newest run of all, because only that one may be
    changed (app/routers/runs.py), so cancelling a run never reopens an older one.
  - A test that has never run is "not_run".
  - A step without a result in the latest run counts as "not_run"
    (this also covers steps added after that run).
"""

from app.status import RequirementStatus, StepResult, TestStatus, requirement_status, test_status


def latest_run_id(conn, test_case_id: int) -> int | None:
    """The newest run of a test, cancelled or not. Only this run may be changed (runs.py)."""
    row = conn.execute(
        "SELECT id FROM test_runs WHERE test_case_id = %s ORDER BY created_at DESC, id DESC LIMIT 1",
        (test_case_id,),
    ).fetchone()
    return row["id"] if row else None


def counted_run_id(conn, test_case_id: int) -> int | None:
    """The newest run that counts for the status: the newest one that was not cancelled."""
    row = conn.execute(
        "SELECT id FROM test_runs WHERE test_case_id = %s AND status <> 'cancelled'"
        " ORDER BY created_at DESC, id DESC LIMIT 1",
        (test_case_id,),
    ).fetchone()
    return row["id"] if row else None


def step_results(conn, test_case_id: int, run_id: int | None) -> list[str]:
    """The result of every step of a test in one run, in step order.

    A step with no result in that run is "not_run". With run_id=None (the test
    never ran) every step is "not_run".
    """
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
    return [row["result"] for row in rows]


def run_status(conn, test_case_id: int, run_id: int) -> TestStatus:
    """Status of one particular run of a test (used for the latest run and for the history)."""
    return test_status(step_results(conn, test_case_id, run_id))


def latest_step_counts(conn, test_case_id: int) -> dict:
    """Steps of the test's latest counted run by result: {"passed", "failed", "not_run", "total"}."""
    results = step_results(conn, test_case_id, counted_run_id(conn, test_case_id))
    counts = {result.value: results.count(result.value) for result in StepResult}
    counts["total"] = len(results)
    return counts


def test_case_status(conn, test_case_id: int) -> TestStatus:
    """Status of a test = status of its latest counted run; never run (or only cancelled runs) = not_run."""
    run_id = counted_run_id(conn, test_case_id)
    if run_id is None:
        return TestStatus.NOT_RUN
    return run_status(conn, test_case_id, run_id)


test_case_status.__test__ = False  # the name starts with "test_"; this is not a pytest test


def run_history(conn, test_case_id: int) -> list[tuple]:
    """(started at, status) of every counted run of a test, oldest first.

    The sprint progress (app/progress.py) uses it to find a test's status on a past day.
    """
    runs = conn.execute(
        "SELECT id, created_at FROM test_runs WHERE test_case_id = %s AND status <> 'cancelled'"
        " ORDER BY created_at, id",
        (test_case_id,),
    ).fetchall()
    return [(r["created_at"], run_status(conn, test_case_id, r["id"])) for r in runs]


def linked_tests(conn, requirement_id: int) -> list[dict]:
    """The tests linked to a requirement, each with its current status."""
    rows = conn.execute(
        """
        SELECT tc.id, tc.title
        FROM test_case_requirements tcr
        JOIN test_cases tc ON tc.id = tcr.test_case_id
        WHERE tcr.requirement_id = %s
        ORDER BY tc.title
        """,
        (requirement_id,),
    ).fetchall()
    for row in rows:
        row["status"] = test_case_status(conn, row["id"])
    return rows


def requirement_status_for(conn, requirement_id: int) -> RequirementStatus:
    return requirement_status(t["status"] for t in linked_tests(conn, requirement_id))
