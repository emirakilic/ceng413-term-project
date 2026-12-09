from typing import Annotated

from fastapi import APIRouter, Form, HTTPException
from fastapi.responses import RedirectResponse

from app import db

router = APIRouter(tags=["epics"])
PRIORITIES = ("low", "medium", "high", "critical")


@router.post("/projects/{project_id}/epics")
def create_epic(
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

        conn.execute(
            "INSERT INTO epics (project_id, title, description, priority) VALUES (%s, %s, %s, %s)",
            (project_id, title, description.strip(), priority),
        )

    return RedirectResponse(detail_url, status_code=303)
