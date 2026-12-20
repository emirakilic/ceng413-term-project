"""Sign-in, sessions and role permissions (app/auth.py, app/routers/login.py, middleware in app/main.py)."""

import re

import pytest
from fastapi.routing import APIRoute

from app import auth, db
from app.main import app
from tests.conftest import TEST_PASSWORD, make_user
from tests.factories import make_test

# --- Passwords (pure) ----------------------------------------------------------------------


def test_password_hash_checks_the_right_password_only():
    stored = auth.hash_password("correct horse")
    assert stored.startswith("scrypt$")
    assert "correct horse" not in stored
    assert auth.verify_password("correct horse", stored)
    assert not auth.verify_password("Correct horse", stored)


def test_same_password_gets_a_different_hash_each_time():
    """A random salt per user: two users with the same password do not share a hash."""
    assert auth.hash_password("same") != auth.hash_password("same")


def test_broken_stored_hash_never_matches():
    assert not auth.verify_password("x", "")
    assert not auth.verify_password("x", "md5$00$00")
    assert not auth.verify_password("x", "scrypt$not-hex$00")


# --- Session cookie (pure) ----------------------------------------------------------------


def test_session_cookie_round_trip():
    assert auth.read_session(auth.make_session(7)) == 7


def test_changed_cookie_is_refused():
    user_id, issued, signature = auth.make_session(7).split(".")
    assert auth.read_session(f"8.{issued}.{signature}") is None  # another user
    assert auth.read_session(f"{user_id}.{int(issued) + 99}.{signature}") is None  # a later time
    assert auth.read_session(f"{user_id}.{issued}.{'0' * 64}") is None  # a made-up signature


def test_garbage_cookie_is_refused():
    for cookie in (None, "", "abc", "1.2", "a.b.c", "1.2.3.4"):
        assert auth.read_session(cookie) is None


def test_cookie_with_other_characters_is_refused_not_an_error():
    """Found by Baran: a non-English letter in the cookie used to raise inside compare_digest (500)."""
    user_id, issued, signature = auth.make_session(7).split(".")
    for cookie in (
        f"{user_id}.{issued}.{signature[:-1]}ş",
        f"{user_id}.{issued}.{signature.upper()}",
        f"٧.{issued}.{signature}",  # an Arabic-Indic seven: isdigit() is True for it
        f"{user_id}.{issued}.{signature}0",
    ):
        assert auth.read_session(cookie) is None


def test_unknown_email_costs_one_scrypt_like_a_wrong_password(monkeypatch, clean_db):
    """Found by Baran: an unknown e-mail used to run scrypt twice, so it took twice as long."""
    make_user("qa")
    calls = []
    real_scrypt = auth.hashlib.scrypt
    monkeypatch.setattr(auth.hashlib, "scrypt", lambda *a, **k: calls.append(1) or real_scrypt(*a, **k))
    with db.connect() as conn:
        assert auth.check_sign_in(conn, "qa@pebble.test", "wrong") is None
        known = len(calls)
        calls.clear()
        assert auth.check_sign_in(conn, "nobody@pebble.test", "wrong") is None
    assert known == len(calls) == 1


def test_cookie_expires():
    cookie = auth.make_session(7, now=1_000_000)
    assert auth.read_session(cookie, now=1_000_000 + auth.SESSION_HOURS * 3600) == 7
    assert auth.read_session(cookie, now=1_000_000 + auth.SESSION_HOURS * 3600 + 1) is None
    assert auth.read_session(cookie, now=1_000_000 - 10) is None  # issued in the future


def test_cookie_made_with_another_secret_is_refused(monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", "first")
    cookie = auth.make_session(7)
    monkeypatch.setenv("SESSION_SECRET", "second")
    assert auth.read_session(cookie) is None


def test_after_sign_in_only_paths_on_this_site():
    assert auth.safe_next("/projects/1?x=2") == "/projects/1?x=2"
    for target in (None, "", "https://evil.example", "//evil.example", "/\\evil.example", "projects"):
        assert auth.safe_next(target) == "/"


# --- Permission table (pure) ---------------------------------------------------------------


def test_roles_per_kind_of_form():
    assert auth.roles_allowed("/projects") == {"admin", "analyst"}
    assert auth.roles_allowed("/epics/3/requirements") == {"admin", "analyst"}
    assert auth.roles_allowed("/tests/3/steps") == {"admin", "analyst", "qa"}
    assert auth.roles_allowed("/runs/3") == {"admin", "qa"}
    assert auth.roles_allowed("/steps/3/delete") == {"admin"}
    assert auth.roles_allowed("/logout") == set(auth.ROLES)


def test_unknown_form_is_admin_only():
    assert auth.roles_allowed("/something/new") == {"admin"}
    assert auth.roles_allowed("/projects/1/delete") == {"admin"}


def test_viewer_may_send_no_form_except_sign_out():
    assert auth.may_post("viewer", "/logout")
    for pattern, _roles in auth.PERMISSIONS:
        # A real path for the pattern: numbers for \d+, the first choice of every (a|b).
        path = re.sub(r"\(([^|)]+)[^)]*\)", r"\1", pattern.replace(r"\d+", "1"))
        if path != "/logout":
            assert not auth.may_post("viewer", path), path


def test_every_form_in_the_app_has_a_rule():
    """A new POST route must be added to PERMISSIONS on purpose (else it is admin-only)."""
    for route in app.routes:
        if isinstance(route, APIRoute) and "POST" in route.methods and route.path != "/login":
            path = re.sub(r"\{[^}]+\}", "1", route.path)
            assert any(re.fullmatch(p, path) for p, _ in auth.PERMISSIONS), f"no rule for POST {route.path}"


# --- Signing in and out ---------------------------------------------------------------------


def test_pages_need_sign_in(anon_client):
    r = anon_client.get("/projects/1/tests?error=x", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/login?next=/projects/1/tests%3Ferror%3Dx"


def test_forms_need_sign_in_too(anon_client):
    r = anon_client.post("/projects", data={"name": "Sneaky"}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"].startswith("/login")
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM projects").fetchone()["n"] == 0


def test_probes_stay_open(anon_client):
    assert anon_client.get("/healthz").status_code == 200
    assert anon_client.get("/readyz").status_code == 200


def test_sign_in_page(anon_client):
    page = anon_client.get("/login?next=/projects").text
    assert "Sign in" in page
    assert 'name="next" value="/projects"' in page
    assert 'aria-label="Main"' not in page  # no menu before signing in


def test_sign_in_and_go_back_to_the_page(anon_client):
    make_user("qa", email="qa@pebble.test")
    r = anon_client.post(
        "/login",
        data={"email": "  QA@Pebble.test ", "password": TEST_PASSWORD, "next": "/projects"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert r.headers["location"] == "/projects"
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert "secure" not in cookie  # plain http in tests
    assert anon_client.get("/projects").status_code == 200


def test_cookie_is_secure_behind_https(anon_client):
    make_user("qa")
    r = anon_client.post(
        "/login",
        data={"email": "qa@pebble.test", "password": TEST_PASSWORD},
        headers={"x-forwarded-proto": "https"},
        follow_redirects=False,
    )
    assert "secure" in r.headers["set-cookie"].lower()


@pytest.mark.parametrize(
    "email,password", [("qa@pebble.test", "wrong"), ("nobody@pebble.test", TEST_PASSWORD)]
)
def test_wrong_sign_in_gives_one_message(anon_client, email, password):
    make_user("qa")
    r = anon_client.post("/login", data={"email": email, "password": password})
    assert r.status_code == 400
    assert "Wrong email or password" in r.text
    assert "set-cookie" not in r.headers


def test_no_redirect_to_another_site(anon_client):
    make_user("qa")
    r = anon_client.post(
        "/login",
        data={"email": "qa@pebble.test", "password": TEST_PASSWORD, "next": "https://evil.example"},
        follow_redirects=False,
    )
    assert r.headers["location"] == "/"


def test_inactive_user_cannot_sign_in_and_is_signed_out(client_as):
    browser = client_as("qa")
    assert browser.get("/").status_code == 200
    with db.connect() as conn:
        conn.execute("UPDATE users SET active = FALSE WHERE email = 'qa@pebble.test'")
    assert browser.get("/", follow_redirects=False).status_code == 303
    r = browser.post("/login", data={"email": "qa@pebble.test", "password": TEST_PASSWORD})
    assert "Wrong email or password" in r.text


def test_sign_out(anon_client):
    make_user("qa")
    anon_client.post("/login", data={"email": "qa@pebble.test", "password": TEST_PASSWORD})
    assert anon_client.get("/", follow_redirects=False).status_code == 200
    r = anon_client.post("/logout", follow_redirects=False)
    assert r.headers["location"] == "/login"
    assert anon_client.get("/", follow_redirects=False).status_code == 303


def test_cookie_with_a_non_english_letter_goes_to_sign_in(anon_client):
    # Sent as raw UTF-8 bytes, the way a browser sends an edited cookie.
    raw = f"{auth.SESSION_COOKIE}=1.2.".encode() + "ş".encode()
    r = anon_client.get("/", headers={b"cookie": raw}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"].startswith("/login")


def test_changed_cookie_signs_nobody_in(anon_client):
    other = make_user("admin")
    cookie = auth.make_session(other).split(".")
    anon_client.cookies.set(auth.SESSION_COOKIE, f"{other + 1}.{cookie[1]}.{cookie[2]}")
    assert anon_client.get("/", follow_redirects=False).status_code == 303


def test_menu_shows_who_is_signed_in(client_as):
    page = client_as("analyst").get("/").text
    assert "analyst@pebble.test" in page
    assert 'action="/logout"' in page


def test_sign_in_without_database(client, no_db):
    r = client.post("/login", data={"email": "a@b.c", "password": "x"})
    assert r.status_code == 503
    assert "needs the database" in r.text


# --- Roles on the server ------------------------------------------------------------------


def test_viewer_can_read_but_not_write(client_as):
    viewer = client_as("viewer")
    assert viewer.get("/projects").status_code == 200
    r = viewer.post("/projects", data={"name": "Mine"})
    assert r.status_code == 403
    assert "viewer" in r.text
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM projects").fetchone()["n"] == 0


def test_analyst_plans_but_does_not_run_tests(client_as, project_id):
    analyst = client_as("analyst")
    assert analyst.post(f"/projects/{project_id}/epics", data={"title": "Transfers"}).status_code == 200
    test_id = make_test(project_id, steps=1)
    assert analyst.post(f"/tests/{test_id}/runs").status_code == 403


def test_qa_writes_and_runs_tests_but_not_requirements(client_as, project_id):
    qa = client_as("qa")
    assert qa.post(f"/projects/{project_id}/epics", data={"title": "Transfers"}).status_code == 403
    assert qa.post(f"/projects/{project_id}/tests", data={"title": "Limit test"}).status_code == 200
    test_id = make_test(project_id, steps=1)
    assert qa.post(f"/tests/{test_id}/runs").status_code == 200


def test_only_admin_deletes(client_as, project_id):
    test_id = make_test(project_id, steps=2)
    with db.connect() as conn:
        step_id = conn.execute(
            "SELECT min(id) AS id FROM test_steps WHERE test_case_id = %s", (test_id,)
        ).fetchone()["id"]
    assert client_as("qa").post(f"/steps/{step_id}/delete").status_code == 403
    assert client_as("admin").post(f"/steps/{step_id}/delete").status_code == 200
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM test_steps").fetchone()["n"] == 1


# --- First admin from the environment -----------------------------------------------------


def test_first_admin_is_created_once(clean_db, monkeypatch, anon_client):
    monkeypatch.setenv("ADMIN_EMAIL", " Boss@Pebble.test ")
    monkeypatch.setenv("ADMIN_PASSWORD", "first password")
    with db.connect() as conn:
        auth.ensure_first_admin(conn)
    monkeypatch.setenv("ADMIN_PASSWORD", "changed later")
    with db.connect() as conn:
        auth.ensure_first_admin(conn)  # a restart must not reset the password
        rows = conn.execute("SELECT email, role FROM users").fetchall()
    assert rows == [{"email": "boss@pebble.test", "role": "admin"}]
    r = anon_client.post("/login", data={"email": "boss@pebble.test", "password": "first password"})
    assert r.status_code == 200 and "Overview" in r.text


def test_no_admin_without_the_variables(clean_db, monkeypatch):
    monkeypatch.delenv("ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    with db.connect() as conn:
        auth.ensure_first_admin(conn)
        assert conn.execute("SELECT count(*) AS n FROM users").fetchone()["n"] == 0
