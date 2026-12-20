"""Sprints: list, create, add/remove requirements, move through states (FR-14 to FR-17).

Built with the same pattern as app/routers/projects.py.

Rules (also in PRODUCT.md):
  - A sprint has a name; start and end dates are optional, but the end cannot be before the start.
  - States only move forward: planned -> active -> closed.
  - A closed sprint is frozen: requirements cannot be added or removed.
  - A sprint can only hold requirements from its own project.
"""

from datetime import date
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import audit, db
from app.status import requirement_status
from app.status_queries import linked_tests
from app.templating import templates

router = APIRouter(tags=["sprints"])

NAME_MAX = 120
NEXT_STATE = {"planned": "active", "active": "closed"}


# --- Pure helpers (no database, unit tested directly) -----------------------


def next_state(state: str) -> str | None:
    """The state a sprint moves to next, or None when it is already closed."""
    return NEXT_STATE.get(state)


def parse_date(value: str) -> date | None:
    """'' -> None, '2026-12-10' -> date. Raises ValueError for anything else."""
    value = value.strip()
    return date.fromisoformat(value) if value else None


def redirect(url: str, error: str = "") -> RedirectResponse:
    if error:
        url += "?error=" + quote(error)
    return RedirectResponse(url, status_code=303)


# --- Database access ----------------------------------------------------------


def require_db() -> None:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")


def get_project(project_id: int) -> dict:
    with db.connect() as conn:
        row = conn.execute("SELECT id, name FROM projects WHERE id = %s", (project_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return row


def get_sprint(sprint_id: int) -> dict:
    with db.connect() as conn:
        row = conn.execute(
            """
            SELECT s.id, s.project_id, s.name, s.start_date, s.end_date, s.state, p.name AS project_name
            FROM sprints s JOIN projects p ON p.id = s.project_id
            WHERE s.id = %s
            """,
            (sprint_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Sprint not found")
    return row


def list_sprints(project_id: int) -> list[dict]:
    with db.connect() as conn:
        return conn.execute(
            """
            SELECT s.id, s.name, s.start_date, s.end_date, s.state,
                   (SELECT count(*) FROM sprint_requirements sr
                    WHERE sr.sprint_id = s.id) AS requirement_count
            FROM sprints s
            WHERE s.project_id = %s
            ORDER BY s.created_at DESC
            """,
            (project_id,),
        ).fetchall()


def sprint_requirements(sprint_id: int) -> list[dict]:
    with db.connect() as conn:
        return conn.execute(
            """
            SELECT r.id, r.title, e.title AS epic_title
            FROM sprint_requirements sr
            JOIN requirements r ON r.id = sr.requirement_id
            JOIN epics e ON e.id = r.epic_id
            WHERE sr.sprint_id = %s
            ORDER BY e.title, r.title
            """,
            (sprint_id,),
        ).fetchall()


def available_requirements(sprint_id: int, project_id: int) -> list[dict]:
    """Requirements of the project that are not in this sprint yet."""
    with db.connect() as conn:
        return conn.execute(
            """
            SELECT r.id, r.title, e.title AS epic_title
            FROM requirements r
            JOIN epics e ON e.id = r.epic_id
            WHERE e.project_id = %s
              AND r.id NOT IN (SELECT requirement_id FROM sprint_requirements WHERE sprint_id = %s)
            ORDER BY e.title, r.title
            """,
            (project_id, sprint_id),
        ).fetchall()


def requirements_with_status(sprint_id: int) -> list[dict]:
    """The sprint's requirements, each with its status and its linked tests (sprint page and board)."""
    requirements = sprint_requirements(sprint_id)
    with db.connect() as conn:
        for r in requirements:
            r["tests"] = linked_tests(conn, r["id"])
            r["status"] = requirement_status(t["status"] for t in r["tests"])
    return requirements


def requirement_project(requirement_id: int) -> int | None:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT e.project_id FROM requirements r JOIN epics e ON e.id = r.epic_id WHERE r.id = %s",
            (requirement_id,),
        ).fetchone()
    return row["project_id"] if row else None


# --- Routes -------------------------------------------------------------------


@router.get("/projects/{project_id}/sprints", response_class=HTMLResponse)
def sprints_page(request: Request, project_id: int, error: str = "") -> HTMLResponse:
    require_db()
    project = get_project(project_id)
    return templates.TemplateResponse(
        request,
        "sprints.html",
        {"project": project, "sprints": list_sprints(project_id), "error": error},
    )


@router.post("/projects/{project_id}/sprints")
def sprints_create(
    request: Request,
    project_id: int,
    name: Annotated[str, Form()] = "",
    start_date: Annotated[str, Form()] = "",
    end_date: Annotated[str, Form()] = "",
) -> RedirectResponse:
    require_db()
    get_project(project_id)
    page = f"/projects/{project_id}/sprints"

    name = name.strip()
    if not name:
        return redirect(page, "Name is required")
    if len(name) > NAME_MAX:
        return redirect(page, "Name is too long")
    try:
        start, end = parse_date(start_date), parse_date(end_date)
    except ValueError:
        return redirect(page, "Dates must look like 2026-12-31")
    if start and end and end < start:
        return redirect(page, "The end date cannot be before the start date")

    with db.connect() as conn:
        row = conn.execute(
            "INSERT INTO sprints (project_id, name, start_date, end_date) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            (project_id, name, start, end),
        ).fetchone()
        audit.record(conn, request, "create", "sprint", row["id"], f"Created sprint {name}", None, name)
    return redirect(page)


@router.get("/sprints/{sprint_id}", response_class=HTMLResponse)
def sprint_page(request: Request, sprint_id: int, error: str = "") -> HTMLResponse:
    require_db()
    sprint = get_sprint(sprint_id)
    requirements = requirements_with_status(sprint_id)
    return templates.TemplateResponse(
        request,
        "sprint_detail.html",
        {
            "sprint": sprint,
            "requirements": requirements,
            "available": available_requirements(sprint_id, sprint["project_id"]),
            "next_state": next_state(sprint["state"]),
            "error": error,
        },
    )


@router.post("/sprints/{sprint_id}/requirements")
def sprint_add_requirement(
    request: Request,
    sprint_id: int,
    requirement_id: Annotated[int, Form()],
) -> RedirectResponse:
    require_db()
    sprint = get_sprint(sprint_id)
    page = f"/sprints/{sprint_id}"

    if sprint["state"] == "closed":
        return redirect(page, "A closed sprint cannot be changed")
    if requirement_project(requirement_id) != sprint["project_id"]:
        return redirect(page, "That requirement is not in this project")

    with db.connect() as conn:
        result = conn.execute(
            "INSERT INTO sprint_requirements (sprint_id, requirement_id) VALUES (%s, %s)"
            " ON CONFLICT DO NOTHING RETURNING requirement_id",
            (sprint_id, requirement_id),
        ).fetchone()
        if result is not None:
            title = conn.execute(
                "SELECT title FROM requirements WHERE id = %s", (requirement_id,)
            ).fetchone()["title"]
            audit.record(
                conn,
                request,
                "change",
                "sprint",
                sprint_id,
                f"Added {title} to {sprint['name']}",
                None,
                title,
            )
    return redirect(page)


@router.post("/sprints/{sprint_id}/requirements/{requirement_id}/remove")
def sprint_remove_requirement(request: Request, sprint_id: int, requirement_id: int) -> RedirectResponse:
    require_db()
    sprint = get_sprint(sprint_id)
    page = f"/sprints/{sprint_id}"

    if sprint["state"] == "closed":
        return redirect(page, "A closed sprint cannot be changed")

    with db.connect() as conn:
        result = conn.execute(
            "DELETE FROM sprint_requirements WHERE sprint_id = %s AND requirement_id = %s",
            (sprint_id, requirement_id),
        )
        if result.rowcount:
            title = conn.execute("SELECT title FROM requirements WHERE id = %s", (requirement_id,)).fetchone()
            audit.record(
                conn,
                request,
                "change",
                "sprint",
                sprint_id,
                f"Removed a requirement from {sprint['name']}",
                title["title"] if title else str(requirement_id),
                None,
            )
    return redirect(page)


@router.post("/sprints/{sprint_id}/state")
def sprint_advance_state(request: Request, sprint_id: int) -> RedirectResponse:
    require_db()
    sprint = get_sprint(sprint_id)
    page = f"/sprints/{sprint_id}"

    new_state = next_state(sprint["state"])
    if new_state is None:
        return redirect(page, "A closed sprint cannot be changed")

    # "AND state = old state": if two people press the button at the same time,
    # only the first click moves the sprint; the second one changes nothing.
    with db.connect() as conn:
        result = conn.execute(
            "UPDATE sprints SET state = %s WHERE id = %s AND state = %s",
            (new_state, sprint_id, sprint["state"]),
        )
        if result.rowcount:
            audit.record(
                conn,
                request,
                "change",
                "sprint",
                sprint_id,
                f"Moved {sprint['name']} to {new_state}",
                sprint["state"],
                new_state,
            )
    return redirect(page)
