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
