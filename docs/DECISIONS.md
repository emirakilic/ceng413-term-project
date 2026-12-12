# Decisions

> Lasting tradeoffs only — newest first. Record one when you choose an auth approach,
> a storage model, a library over the platform default, or anything a later session
> could undo by accident. Supersede old entries instead of stacking essays.

## Template

### YYYY-MM-DD — Title

- **Context:**
- **Decision:**
- **Consequences:**
- **Status:** accepted | superseded

### 2026-12-12 — No delete for projects, epics and requirements; archive instead

- **Context:** The brief asks for archive (FR-01..04), not delete. Every table is linked with `ON DELETE CASCADE`, so deleting an epic would also remove its requirements, their test links, their sprint entries and, through them, the evidence of what was verified.
- **Decision:** Projects can be archived and unarchived; epics and requirements can be edited but not deleted. Same reason as the earlier rule that a step with results cannot be deleted.
- **Consequences:** Traceability and run history stay intact. Wrong entries are corrected by editing; a whole project that is no longer needed is archived.
- **Status:** accepted

### 2026-12-12 — Traceability matrix is calculated on each request

- **Context:** The brief (slide 4) names the chain epic → requirement → test case → step → result. The data already exists in the links and runs.
- **Decision:** `/projects/{id}/traceability` reads it live through `app/status_queries.py`; nothing new is stored.
- **Consequences:** The matrix always agrees with the board and the requirement pages. One query per requirement and test; fine for course-sized projects.
- **Status:** accepted

### 2026-12-08 — Python + FastAPI, server-rendered pages

- **Context:** Course labs use Python; VibeHub ships a FastAPI sample; 15 days to the demo.
- **Decision:** One FastAPI service with Jinja2 templates; no separate frontend.
- **Consequences:** Less code and one deployable; pages reload instead of live updates.
- **Status:** accepted

### 2026-12-08 — Statuses are calculated, not stored

- **Context:** The brief asks for a live status as soon as QA records a result.
- **Decision:** `app/status.py` derives test / requirement / sprint status from step results on each request.
- **Consequences:** No stale status; the rules are pure functions with unit tests.
- **Status:** accepted

### 2026-12-08 — Port 8080, short-lived DB connections

- **Context:** The VibeHub service was created with port 8080; components can restart.
- **Decision:** Listen on `PORT` (default 8080); open a new DB connection per call.
- **Consequences:** Matches the platform; reconnects by design. Fine for this load.
- **Status:** accepted
