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
