"""Tests for linking a test case to the requirements it covers (FR-11)."""

import re

from app import db
from app.status import RequirementStatus
from app.status_queries import requirement_status_for
from tests.factories import make_requirement, make_test


def linked_ids(test_case_id: int) -> list[int]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT requirement_id FROM test_case_requirements"
            " WHERE test_case_id = %s ORDER BY requirement_id",
            (test_case_id,),
        ).fetchall()
    return [r["requirement_id"] for r in rows]


def ticked_ids(page: str) -> list[int]:
    """The requirement ids whose checkbox is ticked on the page (looks at each input, not at the text)."""
    inputs = re.findall(r'<input type="checkbox" name="requirement_id"[^>]*>', page)
    return [int(re.search(r'value="(\d+)"', i).group(1)) for i in inputs if re.search(r"\schecked\b", i)]


def save_links(client, test_case_id: int, requirement_ids: list[int]):
    return client.post(
        f"/tests/{test_case_id}/requirements",
        data={"requirement_id": requirement_ids},
        follow_redirects=False,
    )


def test_detail_page_lists_project_requirements(client, project_id):
    make_requirement(project_id, "Daily transfer limit")
    test_id = make_test(project_id)
    page = client.get(f"/tests/{test_id}").text
    assert "Daily transfer limit" in page
    assert 'name="requirement_id"' in page


def test_detail_page_without_requirements_says_so(client, project_id):
    test_id = make_test(project_id)
    assert "no requirements yet" in client.get(f"/tests/{test_id}").text


def test_link_requirements(client, project_id):
    first = make_requirement(project_id, "Daily limit")
    second = make_requirement(project_id, "Login")
    test_id = make_test(project_id)

    r = save_links(client, test_id, [first, second])
    assert r.status_code == 303
    assert r.headers["location"] == f"/tests/{test_id}"
    assert linked_ids(test_id) == [first, second]

    # The saved links come back as ticked boxes.
    page = client.get(f"/tests/{test_id}").text
    assert ticked_ids(page) == [first, second]


def test_unticking_removes_the_link(client, project_id):
    first = make_requirement(project_id, "Daily limit")
    second = make_requirement(project_id, "Login")
    test_id = make_test(project_id)
    save_links(client, test_id, [first, second])

    save_links(client, test_id, [second])
    assert linked_ids(test_id) == [second]

    save_links(client, test_id, [])  # no box ticked
    assert linked_ids(test_id) == []


def test_requirement_of_another_project_is_rejected(client, project_id):
    mine = make_requirement(project_id, "Mine")
    with db.connect() as conn:
        row = conn.execute("INSERT INTO projects (name) VALUES ('Other') RETURNING id").fetchone()
    other_project = row["id"]
    foreign = make_requirement(other_project, "Not mine")
    test_id = make_test(project_id)
    save_links(client, test_id, [mine])

    r = save_links(client, test_id, [mine, foreign])
    assert "error=" in r.headers["location"]
    assert linked_ids(test_id) == [mine]  # nothing changed


def test_unknown_requirement_id_is_rejected(client, project_id):
    test_id = make_test(project_id)
    r = save_links(client, test_id, [999])
    assert "error=" in r.headers["location"]
    assert linked_ids(test_id) == []


def test_linking_changes_the_requirement_status(client, project_id):
    requirement = make_requirement(project_id, "Daily limit")
    test_id = make_test(project_id)
    with db.connect() as conn:
        assert requirement_status_for(conn, requirement) == RequirementStatus.NO_TESTS

    save_links(client, test_id, [requirement])
    with db.connect() as conn:
        # Linked but never run: the requirement now waits for its test.
        assert requirement_status_for(conn, requirement) == RequirementStatus.WAITING


def test_link_to_unknown_test_returns_404(client, clean_db):
    assert save_links(client, 999, []).status_code == 404


def test_link_without_database(client, no_db):
    assert client.post("/tests/1/requirements").status_code == 503


def test_detail_page_links_to_history(client, project_id):
    test_id = make_test(project_id)
    assert f'href="/tests/{test_id}/history"' in client.get(f"/tests/{test_id}").text
