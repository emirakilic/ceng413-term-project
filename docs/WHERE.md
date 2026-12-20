# Where to change what

> Placement map for agents. Prefer **extending an existing module**.
> A new top-level module needs the vibe-coder's OK, a FEATURES row, and an update here.

## Decision tree

1. **A page or form for one area** (epics, requirements, test cases, sprints, runs, board) →
   its own file in `app/routers/`, following the pattern in `app/routers/projects.py`;
   register it in `app/main.py`, add a nav link in `app/templates/base.html`
2. **HTML** → `app/templates/<area>.html`, extending `base.html`
3. **Status rules** (passed / failed / verified …) → `app/status.py` only, with tests in `tests/test_status.py`; gathering a test's or requirement's results from the database → `app/status_queries.py` (`test_case_status`, `requirement_status_for`)
4. **Tables / columns** → `app/schema.sql` (idempotent `CREATE TABLE IF NOT EXISTS`; new columns with `ALTER TABLE … ADD COLUMN IF NOT EXISTS`)
5. **Probes, start-up, middleware order** → `app/main.py`
6. **Dependencies** → `requirements.in`, then re-pin `requirements.txt` in the same change
7. **Container image** → `Dockerfile` (+ `.dockerignore`)
8. **Pipeline stages** → `scripts/pipeline.sh` (CI calls it from `.github/workflows/ci.yml`)
9. **Tests** → `tests/test_<area>.py`
10. **Product / business rule text** → `PRODUCT.md` (then the code that enforces it)

## Path map

| Area | Path | Notes |
|------|------|--------|
| App entry | `app/main.py` | Probes registered first |
| HTTP routes | `app/routers/*.py` | One file per area |
| Database | `app/db.py`, `app/schema.sql` | Per-call connections from `DATABASE_URL` |
| Status logic | `app/status.py` | Pure functions, no DB |
| Status from DB | `app/status_queries.py` | Takes an open connection; the latest run that was not cancelled counts |
| Sprint progress | `app/progress.py` | Verified requirements per day, calculated from the run history; shown on the home page |
| Sign-in, sessions, who may send which form | `app/auth.py` (rules), `app/routers/login.py` (pages), middleware in `app/main.py` | A new POST route needs a row in `PERMISSIONS` |
| Users, audit log tables | `app/schema.sql` | Audit log is append-only (trigger); users are made inactive, never deleted |
| Evidence files on run steps | `app/routers/attachments.py`, `attachments` table in `app/schema.sql` | Files live in Postgres; type checked from the first bytes |
| Audit history and members | `app/routers/admin_pages.py`, `app/audit.py` | Audit entries are written with the changed data; members are admin-only |
| Sprint board, test history | `app/routers/board.py` | Reads statuses from `status_queries.py`; no writes |
| Overview page (/) | `app/routers/home.py` | Counts and active sprints; works without a database |
| Look and feel, theme | `app/templates/base.html` | All CSS and the theme script in one place; no external fonts or scripts |
| Traceability matrix | `app/routers/traceability.py` | Epic → requirement → test → steps → latest result; no writes |
| Test data helpers | `tests/factories.py` | Insert test cases, steps, runs and results directly |
| Pages | `app/templates/` | Jinja2, auto-escaped |
| Config / secrets | environment only | Key names in `docs/ARCHITECTURE.md`; values live in VibeHub service settings, never in git |
| Tests | `tests/` | DB tests skip without `DATABASE_URL` |
| Quality gate | `scripts/pipeline.sh`, `.github/workflows/ci.yml` | |
| Platform samples | `.vibehub/samples/` | Reference only — not the deployable app |
| Agent maps | `AGENTS.md`, `PRODUCT.md`, `docs/` | Thin indexes — same change-set as code |
| Design prototype | `docs/design/pebble-prototype.html` | One clickable page with fake data (sign-in, roles, audit log, attachments, run cancel); not served by the app, not in the image |

## Do not put here

| Temptation | Put it instead in |
|------------|-------------------|
| Uploads, sessions or job state on local disk | a linked component (object storage, Redis, Postgres) |
| Secrets or URLs as constants | environment variables / platform-mounted config |
| Status calculated inside a template or a route | `app/status.py` |
| SQL built with f-strings | `%s` placeholders with values passed separately |
