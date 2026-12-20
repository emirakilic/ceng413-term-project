"""Projects: list and create (part of FR-01).

This file is also the EXAMPLE PATTERN for every other area. A new area
(epics, requirements, test cases, sprints, runs) gets its own file in
app/routers/, built the same way:

  1. a GET route that reads rows and renders a template,
  2. a POST route that validates the form, writes a row and redirects
     (post/redirect/get, so a page refresh does not submit twice),
  3. SQL with %s placeholders and the values passed separately
     (never build SQL with f-strings: that is how SQL injection happens),
  4. tests in tests/ for the success case and at least one error case.

Then add `app.include_router(...)` in app/main.py and a link in base.html.
"""

from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import audit, db
from app.templating import templates

router = APIRouter(prefix="/projects", tags=["projects"])

NAME_MAX = 120


def list_projects(include_archived: bool = False) -> list[dict]:
    sql = "SELECT id, name, description, archived, created_at FROM projects"
    if not include_archived:
        sql += " WHERE archived = FALSE"
    sql += " ORDER BY created_at DESC"
    with db.connect() as conn:
        return conn.execute(sql).fetchall()


def create_project(name: str, description: str, request: Request | None = None) -> int:
    with db.connect() as conn:
        row = conn.execute(
            "INSERT INTO projects (name, description) VALUES (%s, %s) RETURNING id",
            (name, description),
        ).fetchone()
        if request is not None:
            audit.record(conn, request, "create", "project", row["id"], f"Created project {name}", None, name)
    return row["id"]


@router.get("", response_class=HTMLResponse)
def projects_page(request: Request, error: str = "", include_archived: bool = False) -> HTMLResponse:
    rows = list_projects(include_archived=include_archived) if db.is_configured() else []
    return templates.TemplateResponse(
        request,
        "projects.html",
        {
            "projects": rows,
            "error": error,
            "db_configured": db.is_configured(),
            "include_archived": include_archived,
        },
    )


@router.post("")
def projects_create(
    request: Request,
    name: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
) -> RedirectResponse:
    name = name.strip()
    if not name:
        return RedirectResponse("/projects?error=Name+is+required", status_code=303)
    if len(name) > NAME_MAX:
        return RedirectResponse("/projects?error=Name+is+too+long", status_code=303)
    create_project(name, description.strip(), request)
    return RedirectResponse("/projects", status_code=303)


@router.get("/{project_id}", response_class=HTMLResponse)
def project_detail(request: Request, project_id: int, error: str = "") -> HTMLResponse:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")

    with db.connect() as conn:
        project = conn.execute(
            "SELECT id, name, description, archived FROM projects WHERE id = %s",
            (project_id,),
        ).fetchone()
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")

        # Most important epics first, each with how many requirements it has.
        epics = conn.execute(
            """
            SELECT e.id, e.title, e.description, e.priority,
                   (SELECT count(*) FROM requirements r WHERE r.epic_id = e.id) AS requirement_count
            FROM epics e
            WHERE e.project_id = %s
            ORDER BY CASE e.priority
                       WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3
                     END, e.id
            """,
            (project_id,),
        ).fetchall()

    return templates.TemplateResponse(
        request,
        "project_detail.html",
        {"project": project, "epics": epics, "error": error},
    )


@router.get("/{project_id}/edit", response_class=HTMLResponse)
def project_edit_page(request: Request, project_id: int, error: str = "") -> HTMLResponse:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")

    with db.connect() as conn:
        project = conn.execute(
            "SELECT id, name, description FROM projects WHERE id = %s",
            (project_id,),
        ).fetchone()

    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    return templates.TemplateResponse(
        request,
        "project_edit.html",
        {"project": project, "error": error, "name_max": NAME_MAX},
    )


@router.post("/{project_id}/edit")
def project_edit_save(
    request: Request,
    project_id: int,
    name: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
) -> RedirectResponse:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")

    edit_url = f"/projects/{project_id}/edit"
    name = name.strip()
    if not name:
        return RedirectResponse(f"{edit_url}?error=Name+is+required", status_code=303)
    if len(name) > NAME_MAX:
        return RedirectResponse(f"{edit_url}?error=Name+is+too+long", status_code=303)

    with db.connect() as conn:
        old = conn.execute("SELECT name, description FROM projects WHERE id = %s", (project_id,)).fetchone()
        project = conn.execute(
            "UPDATE projects SET name = %s, description = %s WHERE id = %s RETURNING id",
            (name, description.strip(), project_id),
        ).fetchone()
        if project is not None:
            if old and (old["name"] != name or old["description"] != description.strip()):
                old_summary = f"{old['name']} — {old['description']}"
                new_summary = f"{name} — {description.strip()}"
                audit.record(
                    conn,
                    request,
                    "change",
                    "project",
                    project_id,
                    f"Changed project {name}",
                    old_summary,
                    new_summary,
                )

    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    return RedirectResponse(f"/projects/{project_id}", status_code=303)


@router.post("/{project_id}/archive")
def project_archive(request: Request, project_id: int) -> RedirectResponse:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")

    with db.connect() as conn:
        project = conn.execute(
            "UPDATE projects SET archived = TRUE WHERE id = %s AND archived = FALSE RETURNING id",
            (project_id,),
        ).fetchone()
        if project is not None:
            audit.record(
                conn, request, "change", "project", project_id, "Archived project", "active", "archived"
            )

    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    return RedirectResponse("/projects", status_code=303)


@router.post("/{project_id}/unarchive")
def project_unarchive(request: Request, project_id: int) -> RedirectResponse:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")

    with db.connect() as conn:
        project = conn.execute(
            "UPDATE projects SET archived = FALSE WHERE id = %s AND archived = TRUE RETURNING id",
            (project_id,),
        ).fetchone()
        if project is not None:
            audit.record(
                conn, request, "change", "project", project_id, "Restored project", "archived", "active"
            )

    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    return RedirectResponse(f"/projects/{project_id}", status_code=303)
