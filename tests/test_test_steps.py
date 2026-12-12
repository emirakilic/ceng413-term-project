"""Tests for the test detail page and its ordered steps (FR-10)."""

from app import db
from tests.factories import run


def make_test_case(title: str = "Login with wrong password") -> int:
    """Insert a project and one test case in it; return the test case id."""
    with db.connect() as conn:
        project_id = conn.execute(
            "INSERT INTO projects (name) VALUES (%s) RETURNING id", ("Mobile banking",)
        ).fetchone()["id"]
        return conn.execute(
            "INSERT INTO test_cases (project_id, title) VALUES (%s, %s) RETURNING id",
            (project_id, title),
        ).fetchone()["id"]


def add_step(client, test_case_id: int, action: str, expected: str = ""):
    return client.post(
        f"/tests/{test_case_id}/steps",
        data={"action": action, "expected": expected},
        follow_redirects=False,
    )


def steps_of(test_case_id: int) -> list[dict]:
    """The steps of a test as (id, position, action), sorted by position."""
    with db.connect() as conn:
        return conn.execute(
            "SELECT id, position, action FROM test_steps WHERE test_case_id = %s ORDER BY position",
            (test_case_id,),
        ).fetchall()


def actions_of(test_case_id: int) -> list[str]:
    return [s["action"] for s in steps_of(test_case_id)]


def positions_of(test_case_id: int) -> list[int]:
    return [s["position"] for s in steps_of(test_case_id)]


# --- detail page -----------------------------------------------------------


def test_detail_page_shows_the_test(client, clean_db):
    test_id = make_test_case()
    r = client.get(f"/tests/{test_id}")
    assert r.status_code == 200
    assert "Login with wrong password" in r.text
    assert "No steps yet." in r.text


def test_list_links_to_detail_page(client, clean_db):
    test_id = make_test_case()
    with db.connect() as conn:
        project_id = conn.execute("SELECT project_id FROM test_cases WHERE id = %s", (test_id,)).fetchone()[
            "project_id"
        ]
    page = client.get(f"/projects/{project_id}/tests")
    assert f'href="/tests/{test_id}"' in page.text


def test_unknown_test_returns_404(client, clean_db):
    assert client.get("/tests/999").status_code == 404
    assert add_step(client, 999, "Open the app").status_code == 404


def test_detail_without_database(client, no_db):
    assert client.get("/tests/1").status_code == 503
    assert client.post("/tests/1/steps", data={"action": "x"}).status_code == 503


# --- add step ------------------------------------------------------------


def test_steps_are_added_in_order(client, clean_db):
    test_id = make_test_case()
    r = add_step(client, test_id, "Open the login page", "The form is shown")
    assert r.status_code == 303
    assert r.headers["location"] == f"/tests/{test_id}"
    add_step(client, test_id, "Type a wrong password")
    add_step(client, test_id, "Press Login", "An error is shown")

    assert actions_of(test_id) == ["Open the login page", "Type a wrong password", "Press Login"]
    assert positions_of(test_id) == [1, 2, 3]

    page = client.get(f"/tests/{test_id}").text
    assert page.index("Open the login page") < page.index("Type a wrong password") < page.index("Press Login")


def test_empty_step_action_is_rejected(client, clean_db):
    test_id = make_test_case()
    r = add_step(client, test_id, "   ")
    assert r.status_code == 303
    assert "error=" in r.headers["location"]
    assert steps_of(test_id) == []


def test_html_in_step_is_escaped(client, clean_db):
    test_id = make_test_case()
    add_step(client, test_id, "<script>alert(1)</script>")
    page = client.get(f"/tests/{test_id}").text
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page


# --- edit step -----------------------------------------------------------


def test_edit_step(client, clean_db):
    test_id = make_test_case()
    add_step(client, test_id, "Old text")
    step_id = steps_of(test_id)[0]["id"]

    r = client.post(
        f"/steps/{step_id}/edit",
        data={"action": "New text", "expected": "It works"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert actions_of(test_id) == ["New text"]


def test_edit_step_with_empty_action_is_rejected(client, clean_db):
    test_id = make_test_case()
    add_step(client, test_id, "Keep me")
    step_id = steps_of(test_id)[0]["id"]

    r = client.post(f"/steps/{step_id}/edit", data={"action": ""}, follow_redirects=False)
    assert "error=" in r.headers["location"]
    assert actions_of(test_id) == ["Keep me"]


# --- delete step ---------------------------------------------------------


def test_delete_leaves_no_gap_in_numbers(client, clean_db):
    test_id = make_test_case()
    for action in ["A", "B", "C", "D"]:
        add_step(client, test_id, action)
    step_b = steps_of(test_id)[1]["id"]

    r = client.post(f"/steps/{step_b}/delete", follow_redirects=False)
    assert r.status_code == 303
    assert actions_of(test_id) == ["A", "C", "D"]
    assert positions_of(test_id) == [1, 2, 3]

    # A new step still goes to the end, right after the last number.
    add_step(client, test_id, "E")
    assert positions_of(test_id) == [1, 2, 3, 4]


# --- move up / down ------------------------------------------------------


def test_up_and_down_change_the_order(client, clean_db):
    test_id = make_test_case()
    for action in ["A", "B", "C"]:
        add_step(client, test_id, action)
    step_c = steps_of(test_id)[2]["id"]

    client.post(f"/steps/{step_c}/up")
    assert actions_of(test_id) == ["A", "C", "B"]

    client.post(f"/steps/{step_c}/up")
    assert actions_of(test_id) == ["C", "A", "B"]

    client.post(f"/steps/{step_c}/down")
    assert actions_of(test_id) == ["A", "C", "B"]
    assert positions_of(test_id) == [1, 2, 3]


def test_first_step_cannot_go_up_and_last_cannot_go_down(client, clean_db):
    test_id = make_test_case()
    for action in ["A", "B"]:
        add_step(client, test_id, action)
    first, last = steps_of(test_id)

    assert client.post(f"/steps/{first['id']}/up", follow_redirects=False).status_code == 303
    assert client.post(f"/steps/{last['id']}/down", follow_redirects=False).status_code == 303
    assert actions_of(test_id) == ["A", "B"]


def test_moving_does_not_touch_other_tests(client, clean_db):
    first_test = make_test_case("First")
    with db.connect() as conn:
        project_id = conn.execute(
            "SELECT project_id FROM test_cases WHERE id = %s", (first_test,)
        ).fetchone()["project_id"]
        second_test = conn.execute(
            "INSERT INTO test_cases (project_id, title) VALUES (%s, %s) RETURNING id",
            (project_id, "Second"),
        ).fetchone()["id"]
    add_step(client, first_test, "A")
    add_step(client, second_test, "X")
    add_step(client, first_test, "B")

    step_b = steps_of(first_test)[1]["id"]
    client.post(f"/steps/{step_b}/up")
    assert actions_of(first_test) == ["B", "A"]
    assert actions_of(second_test) == ["X"]
    assert positions_of(second_test) == [1]


def test_unknown_step_returns_404(client, clean_db):
    for path in ["edit", "delete", "up", "down"]:
        assert client.post(f"/steps/999/{path}", data={"action": "x"}).status_code == 404


def test_detail_page_shows_latest_result_of_each_step(client, clean_db):
    test_id = make_test_case()
    for action in ["A", "B"]:
        add_step(client, test_id, action)
    page = client.get(f"/tests/{test_id}").text
    assert "Not run yet" in page

    run(test_id, "passed", "failed")
    page = client.get(f"/tests/{test_id}").text
    assert 'class="badge failed" id="status"' in page
    assert "1/2 steps passed, 1 failed" in page
    assert page.count('<td><span class="badge passed">passed</span></td>') == 1
    assert page.count('<td><span class="badge failed">failed</span></td>') == 1
