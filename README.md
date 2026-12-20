# Pebble: requirement, sprint and test tracker

Pebble takes its name from the initials of the team: **P**ınar, **E**mira, **B**aran.

CENG413 Software Quality Standards term project (Istanbul Okan University, Fall 2026).

A web app where a team tracks a project from its **epics** and **functional requirements**
to **test cases**, **sprints** and **test results**. When QA records a step result, the
status of the test, the requirement and the sprint is calculated again right away.

Traceability: epic → requirement → test case → step → result, shown per project on the
traceability matrix (`/projects/{id}/traceability`).

The overview page (`/`) shows counts and the progress of every active sprint. Every page has a
light and a dark theme; it follows the computer's setting until the theme button is used.

Deployed on VibeHub (project `CENG413 - 230212014`).

## Stack

- Python 3.12, FastAPI, Jinja2 templates (server-rendered pages, no separate frontend)
- PostgreSQL (VibeHub component, reached through `DATABASE_URL`)
- Docker, GitHub Actions

## Project layout

| Path | What it is |
|------|------------|
| `app/main.py` | App entry, health probes, router registration |
| `app/status.py` | Core status rules (step results → test → requirement) |
| `app/db.py`, `app/schema.sql` | Database connection and tables |
| `app/routers/` | One file per area (projects, epics, requirements, …) |
| `app/templates/` | HTML pages |
| `tests/` | Unit and integration tests (pytest) |
| `scripts/pipeline.sh` | Quality gate: lint, test, SAST, secret scan, dependency scan, Dockerfile rules |
| `.github/workflows/ci.yml` | Runs the same gate on every push |
| `PRODUCT.md`, `docs/` | Product rules and maps for the team and AI assistants |
| `AI_LOG.md` | How we used AI tools |

## Run locally

With Docker (app and database together):

```bash
docker compose up --build
# open http://localhost:8080
```

Without Docker for the app (database still in Docker):

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt -r requirements-dev.txt
docker compose up -d db
export DATABASE_URL=postgresql://postgres@localhost:5432/postgres   # Windows PowerShell: $env:DATABASE_URL="..."
uvicorn app.main:app --reload --port 8080
```

The app also starts without `DATABASE_URL`; pages then show that the database is not configured.

To sign in locally, set two environment variables in the same terminal before starting the app:
`ADMIN_EMAIL` (any e-mail) and `ADMIN_PASSWORD` (a password you make up). Bash uses `export NAME=value`,
PowerShell uses `$env:NAME = "value"`. Keep them on your machine: never commit them or share them in the group.

The admin is created once, on the first start with an empty `users` table for that e-mail.

## Tests and quality gate

```bash
pytest                       # database tests are skipped when DATABASE_URL is not set
./scripts/pipeline.sh        # all stages; the gate fails if any stage fails
./scripts/pipeline.sh test   # one stage
```

| Stage | Tool | Checks |
|-------|------|--------|
| lint | ruff | style, unused code, common bugs, some security patterns |
| test | pytest + coverage | tests pass, at least 80% of `app/` covered |
| sast | bandit | risky code patterns |
| secrets | detect-secrets | keys or passwords in the repo |
| deps | pip-audit | known vulnerabilities in pinned dependencies |
| docker | grep rules | pinned base image, non-root user |

## Configuration

All settings come from environment variables. No secrets in the code or the Dockerfile.

| Variable | Set by | Purpose |
|----------|--------|---------|
| `DATABASE_URL` | VibeHub (linked postgres component) | Database connection |
| `PORT` | Dockerfile default `8080` | Listen port |
| `SESSION_SECRET` | VibeHub service settings (Emira) | Signs the sign-in cookie. Without it a random secret is made at start-up, so sessions end on every restart |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | VibeHub service settings (Emira) | The first admin, created once; later accounts come from the Members page |

## Engineering rules (course checklist)

| Rule | Where |
|------|-------|
| Stateless app, data in a VibeHub database | `app/db.py`, nothing written to local disk |
| Non-root user, pinned base image | `Dockerfile` (`USER 10001`, `python:3.12-slim`) |
| Keys and settings from environment variables | `DATABASE_URL`, `PORT`, the sign-in variables in the table above; `.env*` in `.gitignore` |
| Health endpoint and resource limits | `/healthz`, `/readyz`; limits set on the VibeHub service |
| Unit tests and a pipeline with a security check | `tests/`, `scripts/pipeline.sh`, `.github/workflows/ci.yml` |
| README and AI use log | this file, `AI_LOG.md` |

## Dependencies

`requirements.in` lists direct dependencies; `requirements.txt` pins every package
(including indirect ones). The Docker image installs only from `requirements.txt`.
After changing `requirements.in`:

```bash
pip install uv
uv pip compile requirements.in --python-version 3.12 -o requirements.txt
```
