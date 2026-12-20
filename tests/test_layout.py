"""Page layout: lists first, forms that open from a button, epics by priority."""

from app import db
from tests.factories import make_requirement, make_test, run


def make_epic(project_id: int, title: str, priority: str) -> int:
    with db.connect() as conn:
        return conn.execute(
            "INSERT INTO epics (project_id, title, priority) VALUES (%s, %s, %s) RETURNING id",
            (project_id, title, priority),
        ).fetchone()["id"]


def test_new_project_form_is_hidden_until_the_button_opens_it(client, clean_db):
    page = client.get("/projects").text
    assert 'data-open="new-project"' in page
    assert 'id="new-project" hidden' in page


def test_form_is_open_when_there_is_an_error(client, clean_db):
    page = client.get("/projects?error=Name+is+required").text
    assert 'id="new-project" hidden' not in page
    assert "Name is required" in page


def test_project_page_lists_epics_by_priority_with_requirement_counts(client, project_id):
    low = make_epic(project_id, "Statements", "low")
    critical = make_epic(project_id, "Login", "critical")
    high = make_epic(project_id, "Payments", "high")
    with db.connect() as conn:
        for title in ("Show receipt", "Refund"):
            conn.execute("INSERT INTO requirements (epic_id, title) VALUES (%s, %s)", (high, title))

    page = client.get(f"/projects/{project_id}").text
    order = [page.index(f'href="/epics/{epic}"') for epic in (critical, high, low)]
    assert order == sorted(order)  # critical, then high, then low
    assert '<span class="badge prio-critical">critical</span>' in page
    payments_row = page.split(f'href="/epics/{high}"')[1].split("</tr>")[0]
    assert "<td>2</td>" in payments_row


def test_epic_page_shows_the_status_of_each_requirement(client, project_id):
    requirement = make_requirement(project_id, "Daily limit")
    test_id = make_test(project_id, steps=1, requirement_id=requirement)
    run(test_id, "failed")
    with db.connect() as conn:
        epic_id = conn.execute("SELECT epic_id FROM requirements WHERE id = %s", (requirement,)).fetchone()[
            "epic_id"
        ]
    page = client.get(f"/epics/{epic_id}").text
    assert '<td><span class="badge failed">failed</span></td>' in page
    assert 'data-open="new-requirement"' in page


def test_requirement_page_links_its_tests_and_shows_the_path(client, project_id):
    requirement = make_requirement(project_id, "Daily limit")
    test_id = make_test(project_id, steps=1, requirement_id=requirement)
    page = client.get(f"/requirements/{requirement}").text
    assert f'href="/tests/{test_id}"' in page
    assert f'href="/projects/{project_id}"' in page  # breadcrumb back to the project


def test_overview_has_no_system_status_card(client, clean_db):
    page = client.get("/").text
    assert "System status" not in page
    assert "Go to projects" not in page


# --- New look from Baran's prototype -------------------------------------------------------


def test_sign_in_page_has_the_crew_and_no_outside_files(anon_client):
    page = anon_client.get("/login").text
    assert 'id="crew"' in page and page.count('class="crewc"') == 4
    assert "prefers-reduced-motion" in page  # the crew keeps still for people who ask for less motion
    assert 'id="peek"' in page  # show / hide password
    assert "Prototype accounts" not in page  # no demo accounts or shared password on the real sign-in
    for outside in ("fonts.googleapis", "fonts.gstatic", "cdn.", '<link rel="stylesheet"'):
        assert outside not in page


def test_pages_use_the_stone_and_amber_colours(client):
    page = client.get("/").text
    assert "--accent:#e3a03a" in page and "--bg:#f5f3ef" in page
    assert "fonts.googleapis" not in page
