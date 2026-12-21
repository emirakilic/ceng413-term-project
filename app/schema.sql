-- Database schema for the requirements / sprint / test tracker.
-- Runs at app start-up. Every statement is idempotent (IF NOT EXISTS),
-- so running it again on an existing database changes nothing.
--
-- Traceability chain:
--   project -> epic -> requirement -> test_case -> test_step -> step_result

CREATE TABLE IF NOT EXISTS projects (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    archived    BOOLEAN NOT NULL DEFAULT FALSE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Main requirements (epics), entered by the manager.
CREATE TABLE IF NOT EXISTS epics (
    id          SERIAL PRIMARY KEY,
    project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    priority    TEXT NOT NULL DEFAULT 'medium'
                CHECK (priority IN ('low', 'medium', 'high', 'critical')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Functional requirements under an epic, written by the business analyst.
CREATE TABLE IF NOT EXISTS requirements (
    id                  SERIAL PRIMARY KEY,
    epic_id             INTEGER NOT NULL REFERENCES epics(id) ON DELETE CASCADE,
    title               TEXT NOT NULL,
    description         TEXT NOT NULL DEFAULT '',
    acceptance_criteria TEXT NOT NULL DEFAULT '',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Test cases, written by the QA analyst.
CREATE TABLE IF NOT EXISTS test_cases (
    id          SERIAL PRIMARY KEY,
    project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- A test case can cover several requirements, and a requirement can have several tests.
CREATE TABLE IF NOT EXISTS test_case_requirements (
    test_case_id   INTEGER NOT NULL REFERENCES test_cases(id) ON DELETE CASCADE,
    requirement_id INTEGER NOT NULL REFERENCES requirements(id) ON DELETE CASCADE,
    PRIMARY KEY (test_case_id, requirement_id)
);

-- Ordered steps of a test case.
CREATE TABLE IF NOT EXISTS test_steps (
    id           SERIAL PRIMARY KEY,
    test_case_id INTEGER NOT NULL REFERENCES test_cases(id) ON DELETE CASCADE,
    position     INTEGER NOT NULL,
    action       TEXT NOT NULL,
    expected     TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS sprints (
    id          SERIAL PRIMARY KEY,
    project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    start_date  DATE,
    end_date    DATE,
    state       TEXT NOT NULL DEFAULT 'planned'
                CHECK (state IN ('planned', 'active', 'closed')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sprint_requirements (
    sprint_id      INTEGER NOT NULL REFERENCES sprints(id) ON DELETE CASCADE,
    requirement_id INTEGER NOT NULL REFERENCES requirements(id) ON DELETE CASCADE,
    PRIMARY KEY (sprint_id, requirement_id)
);

-- One execution of a test case. Keeping every run gives the result history.
CREATE TABLE IF NOT EXISTS test_runs (
    id           SERIAL PRIMARY KEY,
    test_case_id INTEGER NOT NULL REFERENCES test_cases(id) ON DELETE CASCADE,
    note         TEXT NOT NULL DEFAULT '',
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- A run can be cancelled instead of finished (the cancel page comes in its own change).
-- A cancelled run stays in the history but never counts for a status (app/status_queries.py).
-- ADD COLUMN IF NOT EXISTS keeps this file safe to run again on an existing database.
ALTER TABLE test_runs ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'in_progress'
    CHECK (status IN ('in_progress', 'finished', 'cancelled'));

-- Result of one step inside one run.
CREATE TABLE IF NOT EXISTS step_results (
    id          SERIAL PRIMARY KEY,
    test_run_id INTEGER NOT NULL REFERENCES test_runs(id) ON DELETE CASCADE,
    test_step_id INTEGER NOT NULL REFERENCES test_steps(id) ON DELETE CASCADE,
    result      TEXT NOT NULL CHECK (result IN ('passed', 'failed', 'not_run')),
    evidence    TEXT NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (test_run_id, test_step_id)
);

-- People who can sign in. Roles are global (one role per person for every project).
-- Nobody is deleted: a person who leaves is made inactive, so the audit log keeps who did what.
-- The e-mail is stored in lower case (the app lowers it), so "Emira@..." and "emira@..." are one account.
CREATE TABLE IF NOT EXISTS users (
    id            SERIAL PRIMARY KEY,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE CHECK (email = lower(email)),
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('admin', 'analyst', 'qa', 'viewer')),
    active        BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Who changed what and when. Rows are only ever added (see the trigger below).
-- user_id is empty when nobody was signed in (for example a failed sign-in).
-- ON DELETE RESTRICT: a user who has log entries can never be deleted, only made inactive.
CREATE TABLE IF NOT EXISTS audit_log (
    id          SERIAL PRIMARY KEY,
    at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    user_id     INTEGER REFERENCES users(id) ON DELETE RESTRICT,
    action      TEXT NOT NULL CHECK (action IN ('create', 'change', 'delete', 'run', 'role', 'access')),
    entity_type TEXT NOT NULL,
    entity_id   INTEGER,
    summary     TEXT NOT NULL,
    old_value   TEXT,
    new_value   TEXT
);
CREATE INDEX IF NOT EXISTS audit_log_at ON audit_log (at DESC);

-- The audit log cannot be changed or deleted, not even by a bug in our own code:
-- the database refuses every UPDATE and DELETE on it.
CREATE OR REPLACE FUNCTION audit_log_is_append_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only: rows cannot be changed or deleted';
END;
$$;
DROP TRIGGER IF EXISTS audit_log_append_only ON audit_log;
CREATE TRIGGER audit_log_append_only
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_is_append_only();

-- Evidence files (screenshots, PDFs, text logs) attached to one step of one run.
-- Stored in the database, not on disk: on VibeHub the disk is wiped on every restart,
-- the database is not. The CHECKs repeat the app's limits so a bug cannot store more.
CREATE TABLE IF NOT EXISTS attachments (
    id           SERIAL PRIMARY KEY,
    test_run_id  INTEGER NOT NULL REFERENCES test_runs(id) ON DELETE CASCADE,
    test_step_id INTEGER NOT NULL REFERENCES test_steps(id) ON DELETE CASCADE,
    filename     TEXT NOT NULL,
    content_type TEXT NOT NULL
                 CHECK (content_type IN ('image/png', 'image/jpeg', 'image/webp', 'application/pdf', 'text/plain')),
    size_bytes   INTEGER NOT NULL CHECK (size_bytes BETWEEN 1 AND 5242880),
    data         BYTEA NOT NULL,
    uploaded_by  INTEGER REFERENCES users(id) ON DELETE RESTRICT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS attachments_run ON attachments (test_run_id);

-- Text files (.txt, .log) as evidence, added after the table already existed on the live site.
-- CREATE TABLE IF NOT EXISTS above does nothing to a table that is already there, so the
-- type list is replaced here. DROP ... IF EXISTS + ADD runs safely on every start, on a new
-- database and on an old one. Postgres named the column's CHECK attachments_content_type_check.
ALTER TABLE attachments DROP CONSTRAINT IF EXISTS attachments_content_type_check;
ALTER TABLE attachments ADD CONSTRAINT attachments_content_type_check
    CHECK (content_type IN ('image/png', 'image/jpeg', 'image/webp', 'application/pdf', 'text/plain'));
