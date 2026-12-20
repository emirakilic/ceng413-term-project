from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import audit, db
from app.status_queries import linked_tests, requirement_status_for
from app.templating import templates

router = APIRouter(tags=["requirements"])


def get_epic(conn, epic_id: int) -> dict:
    epic = conn.execute(
        "SELECT e.id, e.project_id, e.title, e.description, e.priority, p.name AS project_name"
        " FROM epics e JOIN projects p ON p.id = e.project_id WHERE e.id = %s",
        (epic_id,),
    ).fetchone()
    if epic is None:
        raise HTTPException(status_code=404, detail="Epic not found")
    return epic


@router.get("/epics/{epic_id}", response_class=HTMLResponse)
def epic_detail(request: Request, epic_id: int, error: str = "") -> HTMLResponse:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")

    with db.connect() as conn:
        epic = get_epic(conn, epic_id)
        requirements = conn.execute(
            "SELECT id, title, description, acceptance_criteria "
            "FROM requirements WHERE epic_id = %s ORDER BY id",
            (epic_id,),
        ).fetchall()
        for requirement in requirements:
            requirement["status"] = requirement_status_for(conn, requirement["id"])

    return templates.TemplateResponse(
        request,
        "epic_detail.html",
        {"epic": epic, "requirements": requirements, "error": error},
    )


@router.post("/epics/{epic_id}/requirements")
def create_requirement(
    request: Request,
    epic_id: int,
    title: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
    acceptance_criteria: Annotated[str, Form()] = "",
) -> RedirectResponse:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")

    detail_url = f"/epics/{epic_id}"
    title = title.strip()

    with db.connect() as conn:
        get_epic(conn, epic_id)
        if not title:
            return RedirectResponse(f"{detail_url}?error=Title+is+required", status_code=303)
        if len(title) > 120:
            return RedirectResponse(f"{detail_url}?error=Title+is+too+long", status_code=303)

        row = conn.execute(
            "INSERT INTO requirements (epic_id, title, description, acceptance_criteria) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            (epic_id, title, description.strip(), acceptance_criteria.strip()),
        ).fetchone()
        audit.record(
            conn, request, "create", "requirement", row["id"], f"Created requirement {title}", None, title
        )

    return RedirectResponse(detail_url, status_code=303)


@router.get("/requirements/{requirement_id}", response_class=HTMLResponse)
def requirement_detail(request: Request, requirement_id: int) -> HTMLResponse:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")

    with db.connect() as conn:
        requirement = conn.execute(
            "SELECT r.id, r.epic_id, r.title, r.description, r.acceptance_criteria,"
            " e.title AS epic_title, e.project_id, p.name AS project_name"
            " FROM requirements r JOIN epics e ON e.id = r.epic_id JOIN projects p ON p.id = e.project_id"
            " WHERE r.id = %s",
            (requirement_id,),
        ).fetchone()

        if requirement is None:
            raise HTTPException(status_code=404, detail="Requirement not found")

        tests = linked_tests(conn, requirement_id)
        status = requirement_status_for(conn, requirement_id)

    return templates.TemplateResponse(
        request,
        "requirement_detail.html",
        {"requirement": requirement, "tests": tests, "status": status},
    )


@router.get("/requirements/{requirement_id}/edit", response_class=HTMLResponse)
def requirement_edit_page(request: Request, requirement_id: int, error: str = "") -> HTMLResponse:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")

    with db.connect() as conn:
        requirement = conn.execute(
            "SELECT id, title, description, acceptance_criteria FROM requirements WHERE id = %s",
            (requirement_id,),
        ).fetchone()

    if requirement is None:
        raise HTTPException(status_code=404, detail="Requirement not found")

    return templates.TemplateResponse(
        request,
        "requirement_edit.html",
        {"requirement": requirement, "error": error},
    )


@router.post("/requirements/{requirement_id}/edit")
def requirement_edit_save(
    request: Request,
    requirement_id: int,
    title: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
    acceptance_criteria: Annotated[str, Form()] = "",
) -> RedirectResponse:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")

    edit_url = f"/requirements/{requirement_id}/edit"
    title = title.strip()
    if not title:
        return RedirectResponse(f"{edit_url}?error=Title+is+required", status_code=303)
    if len(title) > 120:
        return RedirectResponse(f"{edit_url}?error=Title+is+too+long", status_code=303)

    with db.connect() as conn:
        old = conn.execute(
            "SELECT title, description, acceptance_criteria FROM requirements WHERE id = %s",
            (requirement_id,),
        ).fetchone()
        requirement = conn.execute(
            "UPDATE requirements SET title = %s, description = %s, "
            "acceptance_criteria = %s, updated_at = now() WHERE id = %s RETURNING id",
            (title, description.strip(), acceptance_criteria.strip(), requirement_id),
        ).fetchone()
        if (
            requirement is not None
            and old
            and (
                old["title"] != title
                or old["description"] != description.strip()
                or old["acceptance_criteria"] != acceptance_criteria.strip()
            )
        ):
            old_value = (
                f"{old['title']} — {old['description']} — {old['acceptance_criteria']}" if old else None
            )
            new_value = f"{title} — {description.strip()} — {acceptance_criteria.strip()}"
            audit.record(
                conn,
                request,
                "change",
                "requirement",
                requirement_id,
                f"Changed requirement {title}",
                old_value,
                new_value,
            )

    if requirement is None:
        raise HTTPException(status_code=404, detail="Requirement not found")

    return RedirectResponse(f"/requirements/{requirement_id}", status_code=303)


@router.get("/projects/{project_id}/requirements", response_class=HTMLResponse)
def project_requirements(request: Request, project_id: int, epic_id: str = "", q: str = "") -> HTMLResponse:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")

    q = q.strip()
    try:
        selected_epic_id = int(epic_id) if epic_id.strip() else None
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid epic ID") from None
    with db.connect() as conn:
        project = conn.execute(
            "SELECT id, name FROM projects WHERE id = %s",
            (project_id,),
        ).fetchone()
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")

        epics = conn.execute(
            "SELECT id, title FROM epics WHERE project_id = %s ORDER BY title, id",
            (project_id,),
        ).fetchall()

        sql = """
            SELECT r.id, r.title, e.title AS epic_title
            FROM requirements r
            JOIN epics e ON e.id = r.epic_id
            WHERE e.project_id = %s
        """
        params = [project_id]

        if selected_epic_id is not None:
            sql += " AND e.id = %s"
            params.append(selected_epic_id)
        if q:
            escaped_q = q.replace("!", "!!").replace("%", "!%").replace("_", "!_")
            sql += " AND r.title ILIKE %s ESCAPE '!'"
            params.append(f"%{escaped_q}%")

        sql += " ORDER BY r.title, r.id"
        requirements = conn.execute(sql, params).fetchall()
        for requirement in requirements:
            requirement["status"] = requirement_status_for(conn, requirement["id"])

    return templates.TemplateResponse(
        request,
        "project_requirements.html",
        {
            "project": project,
            "epics": epics,
            "requirements": requirements,
            "epic_id": selected_epic_id,
            "q": q,
        },
    )
