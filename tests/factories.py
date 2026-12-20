"""Helpers that insert rows directly, for tests that need test cases, runs and results.

Used by test_status_queries.py and test_board.py. They write straight to the database
because the pages that create these rows are built by other team members.
"""

from app import db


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


def run(test_case_id: int, *results: str, at=None) -> int:
    """Record a run and return its id: results[i] is the result of step i+1.

    Fewer results = later steps not entered. `at` sets when the run started (default: now).
    """
    with db.connect() as conn:
        run_id = conn.execute(
            "INSERT INTO test_runs (test_case_id, created_at) VALUES (%s, COALESCE(%s, now())) RETURNING id",
            (test_case_id, at),
        ).fetchone()["id"]
        steps = conn.execute(
            "SELECT id FROM test_steps WHERE test_case_id = %s ORDER BY position", (test_case_id,)
        ).fetchall()
        for step, result in zip(steps, results, strict=False):
            conn.execute(
                "INSERT INTO step_results (test_run_id, test_step_id, result) VALUES (%s, %s, %s)",
                (run_id, step["id"], result),
            )
    return run_id


def cancel(run_id: int) -> None:
    """Mark a run as cancelled (the cancel page itself is a separate change)."""
    with db.connect() as conn:
        conn.execute("UPDATE test_runs SET status = 'cancelled' WHERE id = %s", (run_id,))
