"""Run a test case and enter a result for each step (FR-18, FR-19).

POST /tests/{id}/runs   start a new run of the test and go to its page
GET  /runs/{id}         one row per step: passed / failed / not run, an evidence note,
                        and the run's status as a badge
POST /runs/{id}         save the results into step_results

Only the LATEST run of a test can be changed. Older runs are history and read-only,
otherwise a red result in the past could be quietly turned green.

The status badge comes from app/status_queries.py (which uses app/status.py);
this file never decides a status itself.
"""

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import audit, db
from app.routers.test_cases import back_to_test, get_test_case, require_db
from app.status import StepResult
from app.status_queries import latest_run_id, run_status
from app.templating import templates

router = APIRouter(tags=["test runs"])

# The only values a step result may have (same list as the CHECK in schema.sql).
ALLOWED_RESULTS = [r.value for r in StepResult]  # passed, failed, not_run


def get_run(conn, run_id: int) -> dict:
    """The run with its test's title and project, or 404 when it does not exist."""
    run = conn.execute(
        "SELECT r.id, r.test_case_id, r.note, r.created_at, t.title, t.project_id"
        " FROM test_runs r JOIN test_cases t ON t.id = r.test_case_id"
        " WHERE r.id = %s",
        (run_id,),
    ).fetchone()
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


def run_steps(conn, run_id: int, test_case_id: int) -> list[dict]:
    """Every step of the test, in order, with its result in this run.

    LEFT JOIN keeps steps that have no result yet; COALESCE shows them as not_run.
    """
    return conn.execute(
        "SELECT ts.id, ts.position, ts.action, ts.expected,"
        " COALESCE(sr.result, 'not_run') AS result, COALESCE(sr.evidence, '') AS evidence"
        " FROM test_steps ts"
        " LEFT JOIN step_results sr ON sr.test_step_id = ts.id AND sr.test_run_id = %s"
        " WHERE ts.test_case_id = %s ORDER BY ts.position",
        (run_id, test_case_id),
    ).fetchall()


def back_to_run(run_id: int, error: str = "") -> RedirectResponse:
    url = f"/runs/{run_id}"
    if error:
        url += "?error=" + quote(error)
    return RedirectResponse(url, status_code=303)


@router.post("/tests/{test_case_id}/runs")
def run_start(request: Request, test_case_id: int) -> RedirectResponse:
    require_db()
    with db.connect() as conn:
        get_test_case(conn, test_case_id)
        has_steps = conn.execute(
            "SELECT 1 FROM test_steps WHERE test_case_id = %s LIMIT 1", (test_case_id,)
        ).fetchone()
        if not has_steps:
            return back_to_test(test_case_id, "Add steps before running the test")
        row = conn.execute(
            "INSERT INTO test_runs (test_case_id) VALUES (%s) RETURNING id", (test_case_id,)
        ).fetchone()
        audit.record(
            conn,
            request,
            "run",
            "test_run",
            row["id"],
            f"Started a run of {get_test_case(conn, test_case_id)['title']}",
        )
    return back_to_run(row["id"])


@router.get("/runs/{run_id}", response_class=HTMLResponse)
def run_page(request: Request, run_id: int, error: str = "") -> HTMLResponse:
    require_db()
    with db.connect() as conn:
        run = get_run(conn, run_id)
        steps = run_steps(conn, run_id, run["test_case_id"])
        status = run_status(conn, run["test_case_id"], run_id)
        is_latest = latest_run_id(conn, run["test_case_id"]) == run_id
        files = conn.execute(
            "SELECT id, test_step_id, filename, content_type, size_bytes FROM attachments"
            " WHERE test_run_id = %s ORDER BY id",
            (run_id,),
        ).fetchall()
    for s in steps:
        s["files"] = [f for f in files if f["test_step_id"] == s["id"]]
    # How many steps have each result, for the summary card (counting only; the status is above).
    counts = {value: sum(1 for s in steps if s["result"] == value) for value in ALLOWED_RESULTS}
    counts["total"] = len(steps)
    return templates.TemplateResponse(
        request,
        "run.html",
        {
            "run": run,
            "steps": steps,
            "status": status,
            "is_latest": is_latest,
            "counts": counts,
            "results": ALLOWED_RESULTS,
            "error": error,
        },
    )


@router.post("/runs/{run_id}")
async def run_save(request: Request, run_id: int) -> RedirectResponse:
    """Save one result (and evidence) per step.

    The form has a field "result-<step id>" and "evidence-<step id>" for every step,
    so the names depend on the steps; that is why the form is read with request.form().
    """
    require_db()
    form = await request.form()
    with db.connect() as conn:
        run = get_run(conn, run_id)
        # An older run is history: refuse to change it.
        if latest_run_id(conn, run["test_case_id"]) != run_id:
            return back_to_run(run_id, "Only the latest run can be changed")
        # Only the steps of this run's test are read; any other field in the form is ignored.
        steps = run_steps(conn, run_id, run["test_case_id"])

        # 1) Check every value first, so a bad value saves nothing at all.
        results = {}
        for step in steps:
            value = str(form.get(f"result-{step['id']}", "not_run"))
            if value not in ALLOWED_RESULTS:
                return back_to_run(run_id, "Result must be passed, failed or not_run")
            results[step["id"]] = value

        # 2) Save. ON CONFLICT: the step already has a result in this run, so update it.
        for step in steps:
            evidence = str(form.get(f"evidence-{step['id']}", "")).strip()
            old = conn.execute(
                "SELECT result, evidence FROM step_results WHERE test_run_id = %s AND test_step_id = %s",
                (run_id, step["id"]),
            ).fetchone()
            conn.execute(
                "INSERT INTO step_results (test_run_id, test_step_id, result, evidence)"
                " VALUES (%s, %s, %s, %s)"
                " ON CONFLICT (test_run_id, test_step_id)"
                " DO UPDATE SET result = EXCLUDED.result, evidence = EXCLUDED.evidence",
                (run_id, step["id"], results[step["id"]], evidence),
            )
            new_result = results[step["id"]]
            if old is None or old["result"] != new_result or old["evidence"] != evidence:
                old_value = f"{old['result']}: {old['evidence']}" if old else None
                new_value = f"{new_result}: {evidence}"
                audit.record(
                    conn,
                    request,
                    "run",
                    "test_run",
                    run_id,
                    f"Recorded step {step['position']} for {run['title']}",
                    old_value,
                    new_value,
                )
        old_note = run["note"]
        new_note = str(form.get("note", "")).strip()
        conn.execute(
            "UPDATE test_runs SET note = %s WHERE id = %s",
            (new_note, run_id),
        )
        if old_note != new_note:
            audit.record(
                conn,
                request,
                "change",
                "test_run",
                run_id,
                f"Changed the note for {run['title']}",
                old_note,
                new_note,
            )
    return back_to_run(run_id)
