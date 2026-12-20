# Invariants

> Must / must-not. Keep about one screen. Read before non-trivial work; if a request
> conflicts with a rule here, ask the vibe-coder.

## Platform (VibeHub — keep this section)

These describe how VibeHub runs every service; breaking them shows up as failed
probes, lost data, or duplicate side effects after a deploy.

- **Health:** unauthenticated `GET /healthz` and `GET /readyz` on the listen port,
  registered before any auth middleware.
- **Config:** settings and secrets come from environment variables or platform-mounted
  files — no secrets, hostnames, public URLs or environment-specific values in source
  or Dockerfile.
- **Port:** listen port, Dockerfile `EXPOSE` and the VibeHub service port agree
  (read `PORT` from env if you like, with the stack's conventional port as fallback).
- **Disk is temporary:** a restart wipes local files. Uploads, sessions and job state
  go to a linked component (object storage, Redis, Postgres).
- **Reconnect:** after a component restart, reconnect through its injected URL — do not
  keep a broken client or a cached IP.
- **Runs on several instances:** scheduled/background work must run once (lock or a
  single worker), not once per instance.
- **Shutdown:** on `SIGTERM`, stop accepting work, finish in-flight requests, close clients.
- **Dependencies:** commit the lock file; the Dockerfile installs exactly what it pins.
  Every build then gets the same versions, and VibeHub can show the full dependency tree
  (direct and transitive) of what runs — without one, versions drift between builds.
- **Login:** browser sign-in goes through the VibeHub login proxy (`VK_*` env) — no
  hand-written OAuth / MSAL flow. Do not set platform-reserved env names yourself.
- **Portability:** drive every integration through env so the app also starts off
  VibeHub (feature off or local fallback when a capability is absent).

## Project — must

- Statuses are calculated by `app/status.py`, never stored or duplicated elsewhere
- Every rule in `app/status.py` has a test in `tests/test_status.py`
- `./scripts/pipeline.sh` passes before pushing to `main`
- SQL uses `%s` placeholders; values are never formatted into SQL strings
- Every team member can explain every file they commit (demo rule)
- The audit log is append-only: never UPDATE or DELETE `audit_log` rows (the database refuses it)
- Users are never deleted, only made inactive (`users.active`)
- Every POST route has a row in `app/auth.py` `PERMISSIONS` (a test enforces it); permissions are checked on the server
- Passwords are stored only as scrypt hashes; `SESSION_SECRET`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` come from the environment only
- Uploaded files go to Postgres (`attachments`), never to local disk; allowed types are checked from the file's bytes
- Members are admin-only; the audit log is readable by admin, analyst and QA. Keep at least one active admin.

## Project — must not

- Commit secrets (`.env`, `.local.env`, keys, tokens) or embed them in git remotes or docs
- Treat local or AI Workspace file edits as a platform deploy
- Treat `.vibehub/samples/` as the deployable application

## Non-goals (for now)

- File uploads for evidence (optional part of the brief)
- A separate JavaScript frontend
