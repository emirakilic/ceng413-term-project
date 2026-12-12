"""Traceability matrix: epic -> requirement -> test case -> steps -> latest result.

/projects/{id}/traceability   one row per requirement of the project: its epic, its linked
                              tests with the result of their latest run (and how many steps
                              passed), and the requirement status. A requirement with no
                              linked test is flagged: that is a coverage gap.

The briefing (slide 4) names this chain as the traceability the product must show.
Statuses come from app/status.py and app/status_queries.py; this file only arranges them.
Nothing is written here and nothing is stored: the matrix is calculated on every request.
"""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app import db
from app.routers.sprints import get_project, require_db
from app.status import RequirementStatus, requirement_status
from app.status_queries import latest_step_counts, linked_tests
from app.templating import templates

router = APIRouter(tags=["traceability"])


# --- Pure helper (no database, unit tested directly) ---------------------------


def matrix_summary(rows: list[dict]) -> dict:
    """Counts for the top of the page.

    covered = requirements with at least one linked test; coverage_percent is 0-100.
    """
    counts = {status.value: 0 for status in RequirementStatus}
    for row in rows:
        counts[RequirementStatus(row["status"]).value] += 1
    total = len(rows)
    uncovered = counts[RequirementStatus.NO_TESTS.value]
    return {
        "total": total,
        "covered": total - uncovered,
        "uncovered": uncovered,
        "coverage_percent": round(100 * (total - uncovered) / total) if total else 0,
        "counts": counts,
    }


# --- Database access ------------------------------------------------------------


def project_matrix(conn, project_id: int) -> list[dict]:
    """Every requirement of the project with its epic, linked tests and status, by epic then title."""
    rows = conn.execute(
        """
        SELECT r.id, r.title, e.id AS epic_id, e.title AS epic_title
        FROM requirements r
        JOIN epics e ON e.id = r.epic_id
        WHERE e.project_id = %s
        ORDER BY e.title, e.id, r.title, r.id
        """,
        (project_id,),
    ).fetchall()
    for row in rows:
        tests = linked_tests(conn, row["id"])
        for test in tests:
            test["steps"] = latest_step_counts(conn, test["id"])
        row["tests"] = tests
        row["status"] = requirement_status(test["status"] for test in tests)
    return rows


# --- Route ----------------------------------------------------------------------


@router.get("/projects/{project_id}/traceability", response_class=HTMLResponse)
def traceability_page(request: Request, project_id: int) -> HTMLResponse:
    require_db()
    project = get_project(project_id)
    with db.connect() as conn:
        rows = project_matrix(conn, project_id)
    return templates.TemplateResponse(
        request,
        "traceability.html",
        {"project": project, "rows": rows, "summary": matrix_summary(rows)},
    )
