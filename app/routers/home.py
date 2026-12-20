"""Overview page (/): counts across all active projects and every active sprint with its progress.

Each active sprint also gets a small chart: how many of its requirements were verified
at the end of each day so far (calculated in app/progress.py, nothing is stored).

Archived projects are left out of the counts. Without a database the page still
opens and only says that the database is not configured (or not reachable).
"""

from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app import db
from app.progress import LOCAL_TIME, local_today, sprint_progress
from app.routers.board import summary
from app.routers.sprints import requirements_with_status
from app.templating import templates

router = APIRouter(tags=["home"])


# --- Pure helper (no database, unit tested directly) ---------------------------


def days_left(end_date: date | None, today: date) -> int | None:
    """Days until the sprint's end date (0 on the last day, negative when it is over); None without a date."""
    if end_date is None:
        return None
    return (end_date - today).days


# --- Database access ------------------------------------------------------------


def overview_counts() -> dict:
    """Counts of projects, requirements, test cases and runs, and of requirements without any test."""
    with db.connect() as conn:
        return conn.execute(
            """
            SELECT
              (SELECT count(*) FROM projects WHERE NOT archived) AS projects,
              (SELECT count(*) FROM requirements r
                 JOIN epics e ON e.id = r.epic_id
                 JOIN projects p ON p.id = e.project_id
                WHERE NOT p.archived) AS requirements,
              (SELECT count(*) FROM test_cases tc
                 JOIN projects p ON p.id = tc.project_id
                WHERE NOT p.archived) AS tests,
              (SELECT count(*) FROM test_runs tr
                 JOIN test_cases tc ON tc.id = tr.test_case_id
                 JOIN projects p ON p.id = tc.project_id
                WHERE NOT p.archived) AS runs,
              (SELECT count(*) FROM requirements r
                 JOIN epics e ON e.id = r.epic_id
                 JOIN projects p ON p.id = e.project_id
                WHERE NOT p.archived
                  AND NOT EXISTS (SELECT 1 FROM test_case_requirements tcr
                                   WHERE tcr.requirement_id = r.id)) AS untested
            """
        ).fetchone()


def active_sprints(today: date) -> list[dict]:
    """Every active sprint of an active project, with the same summary the board shows."""
    with db.connect() as conn:
        sprints = conn.execute(
            """
            SELECT s.id, s.name, s.start_date, s.end_date, s.created_at,
                   p.id AS project_id, p.name AS project_name
            FROM sprints s
            JOIN projects p ON p.id = s.project_id
            WHERE s.state = 'active' AND NOT p.archived
            ORDER BY s.end_date NULLS LAST, s.id
            """
        ).fetchall()
        for sprint in sprints:
            # A sprint without a start date counts from the day it was created.
            start = sprint["start_date"] or sprint["created_at"].astimezone(LOCAL_TIME).date()
            sprint["progress"] = sprint_progress(conn, sprint["id"], start, sprint["end_date"], today)
    for sprint in sprints:
        sprint["summary"] = summary(requirements_with_status(sprint["id"]))
        sprint["days_left"] = days_left(sprint["end_date"], today)
    return sprints


# --- Route ----------------------------------------------------------------------


@router.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    db_configured = db.is_configured()
    db_ok = db.ping()
    counts, sprints = None, []
    if db_ok:
        counts = overview_counts()
        sprints = active_sprints(local_today())
    return templates.TemplateResponse(
        request,
        "index.html",
        {"db_configured": db_configured, "db_ok": db_ok, "counts": counts, "sprints": sprints},
    )
