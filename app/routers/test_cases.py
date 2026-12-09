"""Test cases of a project: list and create (FR-09).

Built with the same pattern as app/routers/projects.py:
GET shows the page, POST validates the form, writes a row and redirects (303).
"""

from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import db
from app.templating import templates

router = APIRouter(tags=["test cases"])

TITLE_MAX = 120


def get_project(project_id: int) -> dict | None:
    """The project row, or None when there is no project with this id."""
    with db.connect() as conn:
        return conn.execute(
            "SELECT id, name FROM projects WHERE id = %s",
            (project_id,),
        ).fetchone()


def list_test_cases(project_id: int) -> list[dict]:
    """All test cases of one project, newest first."""
    with db.connect() as conn:
        return conn.execute(
            "SELECT id, title, description, created_at FROM test_cases"
            " WHERE project_id = %s ORDER BY created_at DESC, id DESC",
            (project_id,),
        ).fetchall()


def create_test_case(project_id: int, title: str, description: str) -> int:
    with db.connect() as conn:
        row = conn.execute(
            "INSERT INTO test_cases (project_id, title, description) VALUES (%s, %s, %s) RETURNING id",
            (project_id, title, description),
        ).fetchone()
    return row["id"]


@router.get("/projects/{project_id}/tests", response_class=HTMLResponse)
def test_cases_page(request: Request, project_id: int, error: str = "") -> HTMLResponse:
    if not db.is_configured():
        return templates.TemplateResponse(request, "test_cases.html", {"db_configured": False})
    project = get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404)
    return templates.TemplateResponse(
        request,
        "test_cases.html",
        {
            "db_configured": True,
            "project": project,
            "test_cases": list_test_cases(project_id),
            "error": error,
        },
    )


@router.post("/projects/{project_id}/tests")
def test_cases_create(
    project_id: int,
    title: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
) -> RedirectResponse:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")
    if get_project(project_id) is None:
        raise HTTPException(status_code=404)
    page = f"/projects/{project_id}/tests"
    title = title.strip()
    if not title:
        return RedirectResponse(page + "?error=Title+is+required", status_code=303)
    if len(title) > TITLE_MAX:
        return RedirectResponse(page + "?error=Title+is+too+long", status_code=303)
    create_test_case(project_id, title, description.strip())
    return RedirectResponse(page, status_code=303)
