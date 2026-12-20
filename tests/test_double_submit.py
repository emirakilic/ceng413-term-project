"""Double submit: pressing "Save" several times quickly saves once (app/main.py, base.html)."""

import pytest

from app import db, main


@pytest.fixture()
def guard_on(monkeypatch):
    monkeypatch.setattr(main, "DUPLICATE_WINDOW", 1.5)
    main._recent_posts.clear()


def project_count() -> int:
    with db.connect() as conn:
        return conn.execute("SELECT count(*) AS n FROM projects").fetchone()["n"]


def test_five_quick_clicks_make_one_project(client, guard_on):
    for _ in range(5):
        r = client.post(
            "/projects",
            data={"name": "Mobile banking"},
            headers={"referer": "http://testserver/projects"},
            follow_redirects=False,
        )
        assert r.status_code == 303
    assert project_count() == 1
    assert r.headers["location"] == "/projects"  # the repeat goes back to the form's page


def test_different_forms_are_all_saved(client, guard_on):
    client.post("/projects", data={"name": "First"})
    client.post("/projects", data={"name": "Second"})
    assert project_count() == 2


def test_same_form_again_later_is_saved(client, guard_on, monkeypatch):
    clock = iter([100.0, 102.0])  # two seconds apart: a new decision, not a double click
    monkeypatch.setattr(main, "clock", lambda: next(clock))
    client.post("/projects", data={"name": "Same"})
    client.post("/projects", data={"name": "Same"})
    assert project_count() == 2


def test_two_people_sending_the_same_form_are_both_saved(client, client_as, guard_on):
    client.post("/projects", data={"name": "Same"})
    client_as("analyst").post("/projects", data={"name": "Same"})
    assert project_count() == 2


def test_repeat_never_redirects_to_another_site(client, guard_on):
    client.post("/projects", data={"name": "X"})
    r = client.post(
        "/projects",
        data={"name": "X"},
        headers={"referer": "https://evil.example//x"},
        follow_redirects=False,
    )
    assert r.headers["location"] == "/x" or r.headers["location"] == "/"
    assert "evil" not in r.headers["location"]


def test_is_repeat_forgets_old_keys(guard_on):
    assert not main.is_repeat("k", 10.0)
    assert main.is_repeat("k", 10.5)
    assert not main.is_repeat("k", 13.0)  # forgotten after the window


def test_pages_block_a_second_send_in_the_browser(client):
    page = client.get("/projects").text
    assert "form.dataset.sent" in page
    assert 'addEventListener("submit"' in page


# --- Found by Baran: file uploads and very large requests ------------------------------


def test_same_file_sent_twice_quickly_is_saved_once(client, guard_on, project_id):
    """A multipart send has a new random boundary every time; the key must ignore it."""
    from tests.factories import make_test, run

    test_id = make_test(project_id, steps=1)
    run_id = run(test_id)
    with db.connect() as conn:
        step_id = conn.execute("SELECT id FROM test_steps WHERE test_case_id = %s", (test_id,)).fetchone()[
            "id"
        ]
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    for _ in range(2):
        client.post(
            f"/runs/{run_id}/steps/{step_id}/attachments",
            files={"file": ("shot.png", png, "image/png")},
            follow_redirects=False,
        )
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM attachments").fetchone()["n"] == 1


def test_boundary_does_not_change_the_key():
    body_a = b"--AAA\r\nContent-Disposition: form-data; name=x\r\n\r\n1\r\n--AAA--"
    body_b = body_a.replace(b"AAA", b"BBB")
    key_a = main.form_key(1, "/p", "multipart/form-data; boundary=AAA", body_a)
    key_b = main.form_key(1, "/p", 'multipart/form-data; boundary="BBB"', body_b)
    assert key_a == key_b
    assert key_a != main.form_key(2, "/p", "multipart/form-data; boundary=AAA", body_a)


def test_request_bigger_than_the_app_accepts_is_refused_unread(client):
    big = b"x" * (main.MAX_POST_BYTES + 1)
    r = client.post("/projects", content=big, headers={"content-type": "application/x-www-form-urlencoded"})
    assert r.status_code == 413
    assert "at most 5 MB" in r.text
    assert project_count() == 0


def test_request_without_a_length_is_refused(client):
    def chunks():
        yield b"name=Streamed"

    r = client.post(
        "/projects", content=chunks(), headers={"content-type": "application/x-www-form-urlencoded"}
    )
    assert r.status_code == 413
    assert project_count() == 0
