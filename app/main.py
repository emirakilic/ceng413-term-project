"""Application entry point.

Run locally:  uvicorn app.main:app --reload --port 8080
On VibeHub the Dockerfile starts it the same way, on the port in $PORT.

Health endpoints are registered first, before any other route or middleware,
so the platform's probes always get an answer.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse

from app import db
from app.routers import board, epics, projects, requirements, runs, sprints, test_cases, traceability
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
        except Exception:  # noqa: BLE001 - the app must start; /readyz reports the problem
            log.exception("db: schema init failed")
    else:
        log.warning("db: DATABASE_URL not set; database features are off")
    yield
    log.info("shutdown: done")


app = FastAPI(title="Requirement, Sprint and Test Tracker", lifespan=lifespan)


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


# --- Pages ------------------------------------------------------------------


@app.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "index.html",
        {"db_configured": db.is_configured(), "db_ok": db.ping()},
    )


app.include_router(projects.router)
app.include_router(sprints.router)
app.include_router(epics.router)
app.include_router(requirements.router)
app.include_router(test_cases.router)
app.include_router(board.router)
app.include_router(runs.router)
app.include_router(traceability.router)
