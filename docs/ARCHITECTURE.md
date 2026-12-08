# Architecture

> About 1–2 screens. Fill the snapshot from VibeHub context (`vibehub_get_context` /
> `GET /api/v1/agent/context`) — never guess values. Re-check after platform setting
> changes and note the date you verified.

## Purpose

One web service that serves HTML pages for tracking projects, epics, requirements, test
cases, sprints and test runs. All data is stored in the linked Postgres database. Test,
requirement and sprint statuses are calculated from step results on every request.

## Stack snapshot (code is the source of truth)

- Language / framework: Python 3.12, FastAPI, Jinja2, psycopg 3
- Entry: `app/main.py` (`uvicorn app.main:app`)
- Listen port: `8080` (from `PORT`) · probes `GET /healthz`, `GET /readyz`

## VibeHub snapshot (verified: 2026-12-08, from the VibeHub UI)

| Field | Value |
|-------|--------|
| Service slug | `ceng413-230212014-web` |
| Source / Dockerfile | repo root / `Dockerfile` |
| Branch | `main` |
| Port / probes | `8080` / `/healthz`, `/readyz` |
| Public web / sign-in | public web on · login not required |
| Linked components | postgres → `DATABASE_URL` |
| Mail / AI gateway | off / off |

## Env keys (names only — never values)

| Key / prefix | Purpose |
|--------------|---------|
| `DATABASE_URL` | Postgres connection (injected by VibeHub) |
| `PORT` | Listen port (Dockerfile default 8080) |

## Trust boundaries

- Browser → app: all input comes from HTML forms; validated in the router, written with
  SQL placeholders, rendered with Jinja2 auto-escaping.
- App → Postgres: only through `DATABASE_URL`, short-lived connections.
- Probes: `/healthz` does no I/O; `/readyz` runs `SELECT 1` when a database is linked.
- No login yet: every visitor can read and write (optional roles feature not started).

## Deploy model

- Build and deploy are VibeHub platform operations, separate from local or AI Workspace
  file edits. Builds clone the configured branch from the git remote — commit and push
  first, with the vibe-coder's OK.
