"""Application entry point.

Run locally:  uvicorn app.main:app --reload --port 8080
On VibeHub the Dockerfile starts it the same way, on the port in $PORT.

Health endpoints are registered first, before any other route or middleware,
so the platform's probes always get an answer.

Every other page needs a signed-in user (see app/auth.py and the middleware below).
"""

import hashlib
import logging
import re
import time
from contextlib import asynccontextmanager
from urllib.parse import quote

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from app import auth, db
from app.routers import (
    admin_pages,
    attachments,
    board,
    epics,
    home,
    login,
    projects,
    requirements,
    runs,
    sprints,
    test_cases,
    traceability,
)
from app.templating import templates

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
log = logging.getLogger("tracker")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Create the tables at start-up when a database is linked.
    # Without DATABASE_URL the app still starts (useful for a first deploy).
    if db.is_configured():
        try:
            db.init_schema()
            with db.connect() as conn:
                auth.ensure_first_admin(conn)  # from ADMIN_EMAIL / ADMIN_PASSWORD, only once
        except Exception:  # noqa: BLE001 - the app must start; /readyz reports the problem
            log.exception("db: schema init failed")
    else:
        log.warning("db: DATABASE_URL not set; database features are off")
    yield
    log.info("shutdown: done")


app = FastAPI(title="Pebble - requirement, sprint and test tracker", lifespan=lifespan)


# --- Health probes (no login, no database work for liveness) ----------------


@app.get("/healthz", response_class=PlainTextResponse)
def healthz() -> str:
    """Liveness: the process is up and answering."""
    return "ok"


@app.get("/readyz")
def readyz() -> JSONResponse:
    """Readiness: may this pod receive traffic? Only if the database answers."""
    if not db.is_configured():
        return JSONResponse({"status": "ok", "database": "not configured"})
    if db.ping():
        return JSONResponse({"status": "ok", "database": "ok"})
    return JSONResponse({"status": "not ready", "database": "unreachable"}, status_code=503)


# --- Sign-in required (everything except the probes and the sign-in page) -------

OPEN_PATHS = {"/healthz", "/readyz", "/login"}


def signed_in_user(cookie: str | None) -> dict | None:
    user_id = auth.read_session(cookie)
    if user_id is None:
        return None
    try:
        with db.connect() as conn:
            return auth.load_user(conn, user_id)
    except psycopg.Error:
        return None  # database down: treated as signed out; the sign-in page says why


# --- Double submit: the same form sent twice in a row is saved once ----------------
# Key = who + where + exactly what was sent. The same key again within DUPLICATE_WINDOW
# seconds is a double click (or a script repeating it), not a new decision.
DUPLICATE_WINDOW = 1.5
_recent_posts: dict[str, float] = {}

# The biggest thing any form here sends is one 5 MB file plus a few fields. A bigger
# request is refused before it is read, so it never fills the memory.
MAX_POST_BYTES = 6 * 1024 * 1024


def clock() -> float:
    return time.monotonic()


def is_repeat(key: str, now: float) -> bool:
    for old_key, at in list(_recent_posts.items()):
        if now - at > DUPLICATE_WINDOW:
            del _recent_posts[old_key]
    if key in _recent_posts:
        return True
    _recent_posts[key] = now
    return False


def form_key(user_id: int, path: str, content_type: str, body: bytes) -> str:
    """What makes two sends "the same form": who, where and what was sent.

    A file upload (multipart) splits its parts with a random "boundary" that is new on
    every send, so the boundary is taken out first; otherwise the same file sent twice
    would never look the same.
    """
    match = re.search(r"boundary=\"?([^\";]+)", content_type)
    if match:
        body = body.replace(match.group(1).encode(), b"")
    return hashlib.sha256(f"{user_id}|{path}|".encode() + body).hexdigest()


def back_to_form(request: Request) -> RedirectResponse:
    """Send a repeated form back to the page it came from (only a path on this site)."""
    referer = request.headers.get("referer", "")
    path = "/" + referer.split("://", 1)[-1].split("/", 1)[-1] if "://" in referer else "/"
    return RedirectResponse(auth.safe_next(path), status_code=303)


@app.middleware("http")
async def sign_in_required(request: Request, call_next):
    # Without a database there are no accounts and no data: every page only says
    # "database not configured", so there is nothing to protect.
    if request.url.path in OPEN_PATHS or not db.is_configured():
        return await call_next(request)
    user = await run_in_threadpool(signed_in_user, request.cookies.get(auth.SESSION_COOKIE))
    if user is None:
        target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse("/login?next=" + quote(target), status_code=303)
    request.state.user = user
    # Forms are checked on the server: hiding a button is not enough.
    if request.method not in ("GET", "HEAD") and not auth.may_post(user["role"], request.url.path):
        return templates.TemplateResponse(request, "forbidden.html", {"role": user["role"]}, status_code=403)
    if request.method == "POST":
        length = request.headers.get("content-length", "")
        if not length.isdigit() or int(length) > MAX_POST_BYTES:
            return templates.TemplateResponse(request, "too_large.html", {}, status_code=413)
        body = await request.body()  # at most MAX_POST_BYTES; Starlette keeps it for the route
        key = form_key(user["id"], request.url.path, request.headers.get("content-type", ""), body)
        if is_repeat(key, clock()):
            log.info("double submit ignored: %s", request.url.path)
            return back_to_form(request)
    return await call_next(request)


# --- Pages ------------------------------------------------------------------
# The overview page (/) lives in app/routers/home.py; every area has its own router.

app.include_router(login.router)
app.include_router(home.router)
app.include_router(projects.router)
app.include_router(sprints.router)
app.include_router(epics.router)
app.include_router(requirements.router)
app.include_router(test_cases.router)
app.include_router(board.router)
app.include_router(runs.router)
app.include_router(attachments.router)
app.include_router(traceability.router)
app.include_router(admin_pages.router)
