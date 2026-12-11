from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import db
from app.status_queries import linked_tests, requirement_status_for
from app.templating import templates

router = APIRouter(tags=["requirements"])


def get_epic(conn, epic_id: int) -> dict:
    epic = conn.execute(
        "SELECT id, project_id, title, description FROM epics WHERE id = %s",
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

    return templates.TemplateResponse(
        request,
        "epic_detail.html",
        {"epic": epic, "requirements": requirements, "error": error},
    )


@router.post("/epics/{epic_id}/requirements")
def create_requirement(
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

        conn.execute(
            "INSERT INTO requirements (epic_id, title, description, acceptance_criteria) "
            "VALUES (%s, %s, %s, %s)",
            (epic_id, title, description.strip(), acceptance_criteria.strip()),
        )

    return RedirectResponse(detail_url, status_code=303)


@router.get("/requirements/{requirement_id}", response_class=HTMLResponse)
def requirement_detail(request: Request, requirement_id: int) -> HTMLResponse:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")

    with db.connect() as conn:
        requirement = conn.execute(
            "SELECT id, epic_id, title, description, acceptance_criteria FROM requirements WHERE id = %s",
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
        requirement = conn.execute(
            "UPDATE requirements SET title = %s, description = %s, "
            "acceptance_criteria = %s, updated_at = now() WHERE id = %s RETURNING id",
            (title, description.strip(), acceptance_criteria.strip(), requirement_id),
        ).fetchone()

    if requirement is None:
        raise HTTPException(status_code=404, detail="Requirement not found")

    return RedirectResponse(f"/requirements/{requirement_id}", status_code=303)
