"""Evidence files on a run's steps: upload, show, delete.

POST /runs/{run_id}/steps/{step_id}/attachments   attach a file (Admin, QA; latest run only)
GET  /attachments/{id}                            show or download it (anyone signed in)
POST /attachments/{id}/delete                     remove it (Admin only)

Rules:
  - Only PNG, JPEG, WebP, PDF, TXT and LOG, at most 5 MB. The type of an image or PDF is
    read from the file's first bytes, never from its name or from what the browser says,
    so "virus.exe" renamed to "photo.png" is refused.
  - Text files have no fixed first bytes, so a file counts as text only when its name
    ends in .txt or .log, it has no zero byte and it reads as UTF-8 (is_text_file).
  - Files live in the database (see schema.sql), so a restart does not lose them.
  - Only the latest run can get new files or lose them, the same rule as its results
    (runs.py): older runs are history, so their evidence stays.
  - A file is sent back with nosniff and a strict Content-Security-Policy, and a PDF or
    a text file is always downloaded, never opened inside our site.
  - Every upload and delete is written to the audit log.
"""

import re
import unicodedata
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import RedirectResponse

from app import audit, db
from app.routers.runs import back_to_run, get_run
from app.routers.test_cases import require_db
from app.status_queries import latest_run_id

router = APIRouter(tags=["attachments"])

MAX_BYTES = 5 * 1024 * 1024  # 5 MB
IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp"}
TEXT_TYPE = "text/plain"
TEXT_EXTENSIONS = (".txt", ".log")


# --- Pure helpers (no database, unit tested directly) ------------------------------


def detect_type(data: bytes) -> str | None:
    """The file's real type from its first bytes ("magic numbers"), or None if not allowed."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def is_text_file(data: bytes, filename: str) -> bool:
    """True for a plain text file: name ends in .txt or .log (any case), no zero byte
    (programs and images have them, text does not) and the bytes read as UTF-8."""
    if not filename.lower().endswith(TEXT_EXTENSIONS):
        return False
    if b"\x00" in data:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def clean_filename(name: str | None) -> str:
    """A safe name to show and to download as: no folders, letters of any language
    (so "ekran görüntüsü.png" stays as it is), digits, ". _ -" and spaces; short."""
    base = unicodedata.normalize("NFC", re.split(r"[\\/]", name or "")[-1])
    base = re.sub(r"[^\w. -]", "_", base).strip(" .")
    return base[:100] or "file"


# --- Routes ---------------------------------------------------------------------------


@router.post("/runs/{run_id}/steps/{step_id}/attachments")
async def attachment_upload(
    request: Request, run_id: int, step_id: int, file: Annotated[UploadFile, File()]
) -> RedirectResponse:
    require_db()
    # Read one byte more than allowed: if it is there, the file is too big.
    data = await file.read(MAX_BYTES + 1)
    with db.connect() as conn:
        run = get_run(conn, run_id)
        step = conn.execute(
            "SELECT id, position FROM test_steps WHERE id = %s AND test_case_id = %s",
            (step_id, run["test_case_id"]),
        ).fetchone()
        if step is None:
            raise HTTPException(status_code=404, detail="Step not found in this run")
        if latest_run_id(conn, run["test_case_id"]) != run_id:
            return back_to_run(run_id, "Only the latest run can get new files")
        if not data:
            return back_to_run(run_id, "Choose a file to attach")
        if len(data) > MAX_BYTES:
            return back_to_run(run_id, "The file is larger than 5 MB")
        name = clean_filename(file.filename)
        content_type = detect_type(data)
        if content_type is None and is_text_file(data, name):
            content_type = TEXT_TYPE
        if content_type is None:
            return back_to_run(run_id, "Only PNG, JPEG, WebP, PDF, TXT or LOG files can be attached")
        row = conn.execute(
            "INSERT INTO attachments (test_run_id, test_step_id, filename, content_type, size_bytes, data,"
            " uploaded_by) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (run_id, step_id, name, content_type, len(data), data, audit.actor_id(request)),
        ).fetchone()
        audit.record(
            conn,
            request,
            "create",
            "attachment",
            row["id"],
            f"Attached {name} to step {step['position']} of {run['title']}",
            None,
            name,
        )
    return back_to_run(run_id)


@router.get("/attachments/{attachment_id}")
def attachment_show(attachment_id: int) -> Response:
    require_db()
    with db.connect() as conn:
        row = conn.execute(
            "SELECT filename, content_type, data FROM attachments WHERE id = %s", (attachment_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="File not found")
    # Images may show in the page; a PDF or a text file is always downloaded.
    disposition = "inline" if row["content_type"] in IMAGE_TYPES else "attachment"
    media_type = row["content_type"]
    if media_type == TEXT_TYPE:
        media_type = "text/plain; charset=utf-8"
    return Response(
        content=bytes(row["data"]),
        media_type=media_type,
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(row['filename'])}",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cache-Control": "private, max-age=300",
        },
    )


@router.post("/attachments/{attachment_id}/delete")
def attachment_delete(request: Request, attachment_id: int) -> RedirectResponse:
    require_db()
    with db.connect() as conn:
        row = conn.execute(
            "SELECT a.test_run_id, a.filename, s.position, t.id AS test_case_id, t.title FROM attachments a"
            " JOIN test_steps s ON s.id = a.test_step_id JOIN test_cases t ON t.id = s.test_case_id"
            " WHERE a.id = %s",
            (attachment_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="File not found")
        if latest_run_id(conn, row["test_case_id"]) != row["test_run_id"]:
            return back_to_run(row["test_run_id"], "Files of an older run are history and cannot be deleted")
        conn.execute("DELETE FROM attachments WHERE id = %s", (attachment_id,))
        audit.record(
            conn,
            request,
            "delete",
            "attachment",
            attachment_id,
            f"Deleted {row['filename']} from step {row['position']} of {row['title']}",
            row["filename"],
            None,
        )
    return back_to_run(row["test_run_id"])
