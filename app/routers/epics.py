from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import audit, db
from app.templating import templates

router = APIRouter(tags=["epics"])
PRIORITIES = ("low", "medium", "high", "critical")


@router.post("/projects/{project_id}/epics")
def create_epic(
    request: Request,
    project_id: int,
    title: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
    priority: Annotated[str, Form()] = "medium",
) -> RedirectResponse:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")

    detail_url = f"/projects/{project_id}"
    title = title.strip()

    with db.connect() as conn:
        project = conn.execute("SELECT id FROM projects WHERE id = %s", (project_id,)).fetchone()
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        if not title:
            return RedirectResponse(f"{detail_url}?error=Title+is+required", status_code=303)
        if len(title) > 120:
            return RedirectResponse(f"{detail_url}?error=Title+is+too+long", status_code=303)
        if priority not in PRIORITIES:
            return RedirectResponse(f"{detail_url}?error=Invalid+priority", status_code=303)

        row = conn.execute(
            "INSERT INTO epics (project_id, title, description, priority) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            (project_id, title, description.strip(), priority),
        ).fetchone()
        audit.record(conn, request, "create", "epic", row["id"], f"Created epic {title}", None, title)

    return RedirectResponse(detail_url, status_code=303)


@router.get("/epics/{epic_id}/edit", response_class=HTMLResponse)
def epic_edit_page(request: Request, epic_id: int, error: str = "") -> HTMLResponse:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")

    with db.connect() as conn:
        epic = conn.execute(
            "SELECT id, title, description, priority FROM epics WHERE id = %s",
            (epic_id,),
        ).fetchone()

    if epic is None:
        raise HTTPException(status_code=404, detail="Epic not found")

    return templates.TemplateResponse(
        request,
        "epic_edit.html",
        {"epic": epic, "priorities": PRIORITIES, "error": error},
    )


@router.post("/epics/{epic_id}/edit")
def epic_edit_save(
    request: Request,
    epic_id: int,
    title: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
    priority: Annotated[str, Form()] = "",
) -> RedirectResponse:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")

    edit_url = f"/epics/{epic_id}/edit"
    title = title.strip()
    if not title:
        return RedirectResponse(f"{edit_url}?error=Title+is+required", status_code=303)
    if len(title) > 120:
        return RedirectResponse(f"{edit_url}?error=Title+is+too+long", status_code=303)
    if priority not in PRIORITIES:
        return RedirectResponse(f"{edit_url}?error=Invalid+priority", status_code=303)

    with db.connect() as conn:
        old = conn.execute(
            "SELECT title, description, priority FROM epics WHERE id = %s", (epic_id,)
        ).fetchone()
        epic = conn.execute(
            "UPDATE epics SET title = %s, description = %s, priority = %s WHERE id = %s RETURNING id",
            (title, description.strip(), priority, epic_id),
        ).fetchone()
        if (
            epic is not None
            and old
            and (
                old["title"] != title
                or old["description"] != description.strip()
                or old["priority"] != priority
            )
        ):
            old_value = f"{old['title']} — {old['description']} ({old['priority']})" if old else None
            new_value = f"{title} — {description.strip()} ({priority})"
            audit.record(
                conn, request, "change", "epic", epic_id, f"Changed epic {title}", old_value, new_value
            )

    if epic is None:
        raise HTTPException(status_code=404, detail="Epic not found")

    return RedirectResponse(f"/epics/{epic_id}", status_code=303)
