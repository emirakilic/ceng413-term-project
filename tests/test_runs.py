"""Tests for running a test case and entering step results (FR-18, FR-19)."""

from app import db
from tests.factories import make_requirement, make_test


def start_run(client, test_case_id: int):
    return client.post(f"/tests/{test_case_id}/runs", follow_redirects=False)


def new_run(client, test_case_id: int) -> int:
    """Start a run through the page and return its id (taken from the redirect)."""
    location = start_run(client, test_case_id).headers["location"]  # "/runs/<id>"
    return int(location.rsplit("/", 1)[1])


def step_ids(test_case_id: int) -> list[int]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id FROM test_steps WHERE test_case_id = %s ORDER BY position", (test_case_id,)
        ).fetchall()
    return [r["id"] for r in rows]


def save_results(client, run_id: int, form: dict):
    return client.post(f"/runs/{run_id}", data=form, follow_redirects=False)


def saved_results(run_id: int) -> list[str]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT sr.result FROM step_results sr JOIN test_steps ts ON ts.id = sr.test_step_id"
            " WHERE sr.test_run_id = %s ORDER BY ts.position",
            (run_id,),
        ).fetchall()
    return [r["result"] for r in rows]


# --- start a run ------------------------------------------------------------


def test_start_run_opens_the_run_page(client, project_id):
    test_id = make_test(project_id, steps=2)
    r = start_run(client, test_id)
    assert r.status_code == 303
    assert r.headers["location"].startswith("/runs/")

    page = client.get(r.headers["location"])
    assert page.status_code == 200
    assert page.text.count('type="radio"') == 2 * 3  # 2 steps x passed / failed / not run


def test_test_without_steps_cannot_run(client, project_id):
    test_id = make_test(project_id, steps=0)
    r = start_run(client, test_id)
    assert "error=" in r.headers["location"]
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM test_runs").fetchone()["n"] == 0


def test_detail_page_has_run_button(client, project_id):
    test_id = make_test(project_id, steps=1)
    assert f'action="/tests/{test_id}/runs"' in client.get(f"/tests/{test_id}").text


# --- enter results ------------------------------------------------------------


def test_save_results(client, project_id):
    test_id = make_test(project_id, steps=2)
    run_id = new_run(client, test_id)
    first, second = step_ids(test_id)

    r = save_results(
        client,
        run_id,
        {
            f"result-{first}": "passed",
            f"evidence-{first}": "Screenshot 1",
            f"result-{second}": "passed",
            "note": "Tried on Android",
        },
    )
    assert r.status_code == 303
    assert saved_results(run_id) == ["passed", "passed"]

    page = client.get(f"/runs/{run_id}").text
    assert "Screenshot 1" in page
    assert "Tried on Android" in page
    assert 'class="badge passed" id="status"' in page


def test_one_failed_step_makes_the_run_failed(client, project_id):
    test_id = make_test(project_id, steps=3)
    run_id = new_run(client, test_id)
    a, b, c = step_ids(test_id)

    save_results(client, run_id, {f"result-{a}": "passed", f"result-{b}": "failed", f"result-{c}": "passed"})
    page = client.get(f"/runs/{run_id}").text
    assert 'class="badge failed" id="status"' in page


def test_step_without_a_result_counts_as_not_run(client, project_id):
    test_id = make_test(project_id, steps=2)
    run_id = new_run(client, test_id)
    first, _ = step_ids(test_id)

    save_results(client, run_id, {f"result-{first}": "passed"})  # second step left empty
    assert saved_results(run_id) == ["passed", "not_run"]
    assert 'class="badge not_run" id="status"' in client.get(f"/runs/{run_id}").text


def test_invalid_result_is_rejected(client, project_id):
    test_id = make_test(project_id, steps=2)
    run_id = new_run(client, test_id)
    first, second = step_ids(test_id)

    r = save_results(client, run_id, {f"result-{first}": "passed", f"result-{second}": "maybe"})
    assert "error=" in r.headers["location"]
    assert saved_results(run_id) == []  # nothing saved, not even the valid first step


def test_saving_again_updates_the_results(client, project_id):
    test_id = make_test(project_id, steps=1)
    run_id = new_run(client, test_id)
    (step,) = step_ids(test_id)

    save_results(client, run_id, {f"result-{step}": "failed"})
    save_results(client, run_id, {f"result-{step}": "passed"})
    assert saved_results(run_id) == ["passed"]  # one row per step, not two


def test_fields_of_other_tests_are_ignored(client, project_id):
    test_id = make_test(project_id, steps=1)
    other_test = make_test(project_id, steps=1)
    run_id = new_run(client, test_id)
    (other_step,) = step_ids(other_test)

    save_results(client, run_id, {f"result-{other_step}": "failed"})
    with db.connect() as conn:
        n = conn.execute(
            "SELECT count(*) AS n FROM step_results WHERE test_step_id = %s", (other_step,)
        ).fetchone()["n"]
    assert n == 0


def test_html_in_evidence_is_escaped(client, project_id):
    test_id = make_test(project_id, steps=1)
    run_id = new_run(client, test_id)
    (step,) = step_ids(test_id)

    save_results(client, run_id, {f"result-{step}": "passed", f"evidence-{step}": "<script>x</script>"})
    page = client.get(f"/runs/{run_id}").text
    assert "<script>x</script>" not in page
    assert "&lt;script&gt;" in page


# --- the demo chain: a failed step turns the board red ------------------------


def test_failed_step_turns_the_requirement_red_on_the_board(client, project_id):
    requirement = make_requirement(project_id, "Daily limit")
    test_id = make_test(project_id, steps=2, requirement_id=requirement)
    with db.connect() as conn:
        sprint_id = conn.execute(
            "INSERT INTO sprints (project_id, name) VALUES (%s, 'Sprint 1') RETURNING id", (project_id,)
        ).fetchone()["id"]
        conn.execute("INSERT INTO sprint_requirements VALUES (%s, %s)", (sprint_id, requirement))

    run_id = new_run(client, test_id)
    first, second = step_ids(test_id)
    save_results(client, run_id, {f"result-{first}": "passed", f"result-{second}": "failed"})

    board = client.get(f"/sprints/{sprint_id}/board").text
    assert "failed-card" in board
    assert "1 failed" in board


# --- a step with results cannot be deleted (finding from the PR #5 review) ----


def test_step_with_results_cannot_be_deleted(client, project_id):
    test_id = make_test(project_id, steps=2)
    run_id = new_run(client, test_id)
    first, second = step_ids(test_id)
    save_results(client, run_id, {f"result-{first}": "passed", f"result-{second}": "failed"})

    r = client.post(f"/steps/{second}/delete", follow_redirects=False)
    assert "error=" in r.headers["location"]
    assert step_ids(test_id) == [first, second]  # still there
    assert 'class="badge failed" id="status"' in client.get(f"/runs/{run_id}").text  # still failed


def test_step_without_results_can_still_be_deleted(client, project_id):
    test_id = make_test(project_id, steps=2)
    first, second = step_ids(test_id)
    r = client.post(f"/steps/{second}/delete", follow_redirects=False)
    assert r.headers["location"] == f"/tests/{test_id}"
    assert step_ids(test_id) == [first]


# --- 404 and 503 ------------------------------------------------------------


def test_unknown_test_or_run_returns_404(client, clean_db):
    assert start_run(client, 999).status_code == 404
    assert client.get("/runs/999").status_code == 404
    assert client.post("/runs/999", data={}).status_code == 404


def test_runs_without_database(client, no_db):
    assert client.post("/tests/1/runs").status_code == 503
    assert client.get("/runs/1").status_code == 503
    assert client.post("/runs/1", data={}).status_code == 503


# --- only the latest run can be changed (finding from the PR #9 review) -------


def test_older_run_cannot_be_changed(client, project_id):
    test_id = make_test(project_id, steps=1)
    (step,) = step_ids(test_id)
    old_run = new_run(client, test_id)
    save_results(client, old_run, {f"result-{step}": "failed"})
    new = new_run(client, test_id)
    save_results(client, new, {f"result-{step}": "passed"})

    # Try to turn the old red result green afterwards.
    r = save_results(client, old_run, {f"result-{step}": "passed"})
    assert "error=" in r.headers["location"]
    assert saved_results(old_run) == ["failed"]  # history unchanged
    assert 'class="badge failed" id="status"' in client.get(f"/runs/{old_run}").text


def test_older_run_page_is_read_only(client, project_id):
    test_id = make_test(project_id, steps=1)
    old_run = new_run(client, test_id)
    new = new_run(client, test_id)

    old_page = client.get(f"/runs/{old_run}").text
    assert "read-only" in old_page
    assert "Save results" not in old_page
    assert "disabled" in old_page

    new_page = client.get(f"/runs/{new}").text
    assert "Save results" in new_page
    assert "read-only" not in new_page
