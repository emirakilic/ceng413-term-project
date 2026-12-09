"""Sprint board and test history (FR-20 to FR-24).

/sprints/{id}/board   every requirement of the sprint in one of four columns by status,
                      with a summary on top. A failed step anywhere turns its card red.
/tests/{id}/history   every run of a test, newest first, with the status of each run.

The statuses come from app/status_queries.py; this file only arranges them for the page.
"""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from app import db
from app.routers.sprints import get_sprint, require_db, requirements_with_status
from app.status import RequirementStatus
from app.status_queries import run_status
from app.templating import templates

router = APIRouter(tags=["board"])

# Column order on the board: problems first, done last.
COLUMNS = [
    (RequirementStatus.FAILED, "Failed"),
    (RequirementStatus.WAITING, "Waiting for tests"),
    (RequirementStatus.NO_TESTS, "No tests"),
    (RequirementStatus.VERIFIED, "Verified"),
]


# --- Pure helpers (no database, unit tested directly) -----------------------


def board_columns(requirements: list[dict]) -> list[dict]:
    """Group requirements (each with a "status") into the four board columns, in COLUMNS order."""
    return [
        {"status": status, "label": label, "items": [r for r in requirements if r["status"] == status]}
        for status, label in COLUMNS
    ]


def summary(requirements: list[dict]) -> dict:
    """How many requirements are in each status, and the share that is verified (0-100)."""
    counts = {status.value: 0 for status, _ in COLUMNS}
    for r in requirements:
        counts[RequirementStatus(r["status"]).value] += 1
    total = len(requirements)
    verified = counts[RequirementStatus.VERIFIED.value]
    return {
        "total": total,
        "counts": counts,
        "verified_percent": round(100 * verified / total) if total else 0,
    }


# --- Routes ---------------------------------------------------------------------


@router.get("/sprints/{sprint_id}/board", response_class=HTMLResponse)
def board_page(request: Request, sprint_id: int) -> HTMLResponse:
    require_db()
    sprint = get_sprint(sprint_id)
    requirements = requirements_with_status(sprint_id)
    return templates.TemplateResponse(
        request,
        "board.html",
        {"sprint": sprint, "columns": board_columns(requirements), "summary": summary(requirements)},
    )


@router.get("/tests/{test_case_id}/history", response_class=HTMLResponse)
def history_page(request: Request, test_case_id: int) -> HTMLResponse:
    require_db()
    with db.connect() as conn:
        test_case = conn.execute(
            "SELECT id, project_id, title FROM test_cases WHERE id = %s", (test_case_id,)
        ).fetchone()
        if test_case is None:
            raise HTTPException(status_code=404, detail="Test case not found")
        runs = conn.execute(
            "SELECT id, note, created_at FROM test_runs WHERE test_case_id = %s"
            " ORDER BY created_at DESC, id DESC",
            (test_case_id,),
        ).fetchall()
        for run in runs:
            run["status"] = run_status(conn, test_case_id, run["id"])
    return templates.TemplateResponse(request, "history.html", {"test_case": test_case, "runs": runs})
