"""Tests for copying a test case (FR-12)."""

from app import db
from tests.factories import make_requirement, make_test, run


def copy(client, test_case_id: int):
    return client.post(f"/tests/{test_case_id}/copy", follow_redirects=False)


def new_id_from(response) -> int:
    return int(response.headers["location"].rsplit("/", 1)[1])  # "/tests/<id>"


def steps_of(test_case_id: int) -> list[dict]:
    with db.connect() as conn:
        return conn.execute(
            "SELECT id, position, action, expected FROM test_steps WHERE test_case_id = %s ORDER BY position",
            (test_case_id,),
        ).fetchall()


def row_of(test_case_id: int) -> dict:
    with db.connect() as conn:
        return conn.execute(
            "SELECT project_id, title, description FROM test_cases WHERE id = %s", (test_case_id,)
        ).fetchone()


def test_copy_gets_copy_of_title_and_opens_the_new_test(client, project_id):
    original = make_test(project_id, steps=2)  # title "Limit test"
    r = copy(client, original)
    assert r.status_code == 303
    new = new_id_from(r)
    assert new != original

    row = row_of(new)
    assert row["title"] == "Copy of Limit test"
    assert row["project_id"] == project_id
    assert "Copy of Limit test" in client.get(f"/tests/{new}").text


def test_copied_steps_match_but_are_separate_rows(client, project_id):
    original = make_test(project_id, steps=0)
    # Different texts, so a wrong order or a mixed-up expected result would be caught.
    for action, expected in [
        ("Open the app", "Login page"),
        ("Log in", "Home page"),
        ("Log out", "Login page"),
    ]:
        client.post(f"/tests/{original}/steps", data={"action": action, "expected": expected})
    new = new_id_from(copy(client, original))

    old_steps, new_steps = steps_of(original), steps_of(new)
    same_content = [(s["position"], s["action"], s["expected"]) for s in old_steps]
    assert [(s["position"], s["action"], s["expected"]) for s in new_steps] == same_content
    # Separate rows: no step id is shared.
    assert not {s["id"] for s in old_steps} & {s["id"] for s in new_steps}

    # Changing the copy does not change the original.
    client.post(f"/steps/{new_steps[0]['id']}/edit", data={"action": "Changed in the copy"})
    assert steps_of(original)[0]["action"] == "Open the app"


def test_copy_keeps_requirement_links(client, project_id):
    requirement = make_requirement(project_id, "Daily limit")
    original = make_test(project_id, steps=1, requirement_id=requirement)
    new = new_id_from(copy(client, original))
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT requirement_id FROM test_case_requirements WHERE test_case_id = %s", (new,)
        ).fetchall()
    assert [r["requirement_id"] for r in rows] == [requirement]


def test_copy_does_not_copy_runs(client, project_id):
    original = make_test(project_id, steps=1)
    run(original, "failed")
    new = new_id_from(copy(client, original))
    with db.connect() as conn:
        row = conn.execute("SELECT count(*) AS n FROM test_runs WHERE test_case_id = %s", (new,)).fetchone()
    assert row["n"] == 0
    assert 'class="badge not_run" id="status"' in client.get(f"/tests/{new}").text


def test_copy_title_stays_within_the_limit(client, project_id):
    with db.connect() as conn:
        long_id = conn.execute(
            "INSERT INTO test_cases (project_id, title) VALUES (%s, %s) RETURNING id", (project_id, "x" * 120)
        ).fetchone()["id"]
    new = new_id_from(copy(client, long_id))
    title = row_of(new)["title"]
    assert title.startswith("Copy of ")
    assert len(title) == 120


def test_copy_of_an_empty_test_works(client, project_id):
    original = make_test(project_id, steps=0)
    new = new_id_from(copy(client, original))
    assert steps_of(new) == []


def test_copy_unknown_test_returns_404(client, clean_db):
    assert copy(client, 999).status_code == 404


def test_copy_without_database(client, no_db):
    assert client.post("/tests/1/copy").status_code == 503


def test_detail_page_has_copy_button(client, project_id):
    test_id = make_test(project_id, steps=1)
    assert f'action="/tests/{test_id}/copy"' in client.get(f"/tests/{test_id}").text
