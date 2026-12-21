"""Evidence files on a run's steps (app/routers/attachments.py)."""

from app import db
from app.routers.attachments import MAX_BYTES, clean_filename, detect_type, is_text_file
from app.templating import filesize
from tests.factories import make_test, run

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 32
PDF = b"%PDF-1.7\n" + b"\x00" * 64


# --- Pure helpers ------------------------------------------------------------------------


def test_type_comes_from_the_first_bytes():
    assert detect_type(PNG) == "image/png"
    assert detect_type(JPEG) == "image/jpeg"
    assert detect_type(WEBP) == "image/webp"
    assert detect_type(PDF) == "application/pdf"
    assert detect_type(b"MZ\x90\x00 an exe file") is None
    assert detect_type(b"<svg onload=alert(1)>") is None
    assert detect_type(b"") is None


def test_text_file_needs_the_right_name_no_zero_byte_and_utf8():
    assert is_text_file(b"GET /login 500", "server.log")
    assert is_text_file(b"plain notes", "notes.TXT")
    assert is_text_file("Hata: bağlantı koptu".encode(), "işlem günlüğü.log")
    assert not is_text_file(b"plain notes", "notes.html")
    assert not is_text_file(b"plain notes", "notes.txt.exe")
    assert not is_text_file(b"plain notes", "notes")
    assert not is_text_file(b"MZ\x90\x00 program", "notes.txt")  # zero byte: not text
    assert not is_text_file(b"\xff\xfe\xfa bad", "notes.txt")  # not UTF-8


def test_filename_is_made_safe():
    assert clean_filename("screen shot.png") == "screen shot.png"
    assert clean_filename("C:\\Users\\emira\\Desktop\\a.png") == "a.png"
    assert clean_filename("../../etc/passwd") == "passwd"
    assert clean_filename('a"<b>;.png') == "a__b__.png"
    assert clean_filename("") == clean_filename(None) == clean_filename("...") == "file"
    assert len(clean_filename("x" * 300 + ".png")) == 100


def test_turkish_letters_stay_in_the_name():
    """Found by Baran: "ekran görüntüsü.png" used to become "ekran g_r_nt_s_.png"."""
    assert clean_filename("ekran görüntüsü.png") == "ekran görüntüsü.png"
    assert clean_filename("Şirket İçi Çıktı ğ.pdf") == "Şirket İçi Çıktı ğ.pdf"


def test_sizes_people_can_read():
    """Found by Baran: files under 1 KB used to show as "0 KB"."""
    assert filesize(500) == "500 B"
    assert filesize(1023) == "1023 B"
    assert filesize(48_000) == "47 KB"
    assert filesize(5 * 1024 * 1024) == "5.0 MB"


# --- Helpers for the route tests ------------------------------------------------------------


def a_run(project_id: int) -> tuple[int, int, int]:
    """A test with two steps and one run: (test id, run id, id of step 1)."""
    test_id = make_test(project_id, steps=2)
    run_id = run(test_id)
    with db.connect() as conn:
        step_id = conn.execute(
            "SELECT id FROM test_steps WHERE test_case_id = %s AND position = 1", (test_id,)
        ).fetchone()["id"]
    return test_id, run_id, step_id


def upload(browser, run_id: int, step_id: int, data: bytes, name: str = "shot.png"):
    return browser.post(
        f"/runs/{run_id}/steps/{step_id}/attachments",
        files={"file": (name, data, "image/png")},
        follow_redirects=False,
    )


def files_of(run_id: int) -> list[dict]:
    with db.connect() as conn:
        return conn.execute(
            "SELECT id, filename, content_type, size_bytes, uploaded_by FROM attachments"
            " WHERE test_run_id = %s",
            (run_id,),
        ).fetchall()


# --- Upload ---------------------------------------------------------------------------------


def test_qa_attaches_a_screenshot_and_it_shows_on_the_run(client_as, project_id):
    _, run_id, step_id = a_run(project_id)
    qa = client_as("qa")
    r = upload(qa, run_id, step_id, PNG, "login error.png")
    assert r.status_code == 303 and r.headers["location"] == f"/runs/{run_id}"
    [saved] = files_of(run_id)
    assert (saved["filename"], saved["content_type"], saved["size_bytes"]) == (
        "login error.png",
        "image/png",
        len(PNG),
    )
    assert saved["uploaded_by"] is not None
    page = qa.get(f"/runs/{run_id}").text
    assert f'src="/attachments/{saved["id"]}"' in page
    assert "login error.png" in page


def test_the_type_the_browser_sends_is_ignored(client, project_id):
    """A PDF sent as "image/png" is stored as a PDF; an exe renamed to .png is refused."""
    _, run_id, step_id = a_run(project_id)
    upload(client, run_id, step_id, PDF, "report.png")
    assert files_of(run_id)[0]["content_type"] == "application/pdf"
    r = upload(client, run_id, step_id, b"MZ\x90\x00 an exe file", "photo.png")
    assert "Only+PNG" in r.headers["location"] or "Only%20PNG" in r.headers["location"]
    assert len(files_of(run_id)) == 1


def test_file_over_5_mb_is_refused(client, project_id):
    _, run_id, step_id = a_run(project_id)
    r = upload(client, run_id, step_id, PNG + b"\x00" * (MAX_BYTES - len(PNG) + 1))
    assert "5%20MB" in r.headers["location"]
    assert files_of(run_id) == []


def test_exactly_5_mb_is_allowed(client, project_id):
    _, run_id, step_id = a_run(project_id)
    upload(client, run_id, step_id, PNG + b"\x00" * (MAX_BYTES - len(PNG)))
    assert files_of(run_id)[0]["size_bytes"] == MAX_BYTES


def test_empty_file_is_refused(client, project_id):
    _, run_id, step_id = a_run(project_id)
    r = upload(client, run_id, step_id, b"")
    assert "Choose" in r.headers["location"]


def test_older_run_gets_no_new_files(client, project_id):
    test_id, old_run, step_id = a_run(project_id)
    run(test_id)  # a newer run: the first one is now history
    r = upload(client, old_run, step_id, PNG)
    assert "latest" in r.headers["location"]
    assert files_of(old_run) == []
    assert "Evidence files" in client.get(f"/runs/{old_run}").text
    assert 'type="file"' not in client.get(f"/runs/{old_run}").text


def test_step_of_another_test_is_refused(client, project_id):
    _, run_id, _ = a_run(project_id)
    _, _, other_step = a_run(project_id)
    assert upload(client, run_id, other_step, PNG).status_code == 404


def test_analyst_and_viewer_cannot_attach(client_as, project_id):
    _, run_id, step_id = a_run(project_id)
    for role in ("analyst", "viewer"):
        browser = client_as(role)
        assert upload(browser, run_id, step_id, PNG).status_code == 403
        assert 'type="file"' not in browser.get(f"/runs/{run_id}").text
    assert files_of(run_id) == []


# --- Show -------------------------------------------------------------------------------------


def test_image_is_shown_safely(client_as, project_id):
    _, run_id, step_id = a_run(project_id)
    upload(client_as("qa"), run_id, step_id, PNG, "shot.png")
    file_id = files_of(run_id)[0]["id"]
    r = client_as("viewer").get(f"/attachments/{file_id}")  # every signed-in role may look
    assert r.status_code == 200
    assert r.content == PNG
    assert r.headers["content-type"] == "image/png"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in r.headers["content-security-policy"]
    assert r.headers["content-disposition"].startswith("inline")


def test_pdf_is_always_downloaded(client, project_id):
    _, run_id, step_id = a_run(project_id)
    upload(client, run_id, step_id, PDF, "report.pdf")
    r = client.get(f"/attachments/{files_of(run_id)[0]['id']}")
    assert r.headers["content-disposition"] == "attachment; filename*=UTF-8''report.pdf"


def test_files_need_sign_in(client, anon_client, project_id):
    _, run_id, step_id = a_run(project_id)
    upload(client, run_id, step_id, PNG)
    r = anon_client.get(f"/attachments/{files_of(run_id)[0]['id']}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")


def test_missing_file_is_404(client):
    assert client.get("/attachments/999").status_code == 404
    assert client.post("/attachments/999/delete").status_code == 404


# --- Delete and audit ---------------------------------------------------------------------------


def test_only_admin_deletes_and_both_are_logged(client_as, project_id):
    _, run_id, step_id = a_run(project_id)
    qa = client_as("qa")
    upload(qa, run_id, step_id, PNG, "shot.png")
    file_id = files_of(run_id)[0]["id"]
    assert qa.post(f"/attachments/{file_id}/delete").status_code == 403
    r = client_as("admin").post(f"/attachments/{file_id}/delete", follow_redirects=False)
    assert r.headers["location"] == f"/runs/{run_id}"
    assert files_of(run_id) == []
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT action, summary FROM audit_log WHERE entity_type = 'attachment' ORDER BY id"
        ).fetchall()
    assert [r["action"] for r in rows] == ["create", "delete"]
    assert "shot.png" in rows[0]["summary"] and "step 1" in rows[0]["summary"]


def test_files_of_an_older_run_cannot_be_deleted(client, project_id):
    """Found by Baran: an older run is history, so its evidence must stay (like its results)."""
    test_id, old_run, step_id = a_run(project_id)
    upload(client, old_run, step_id, PNG)
    file_id = files_of(old_run)[0]["id"]
    run(test_id)  # a newer run
    r = client.post(f"/attachments/{file_id}/delete", follow_redirects=False)
    assert "older" in r.headers["location"]
    assert len(files_of(old_run)) == 1
    assert f"/attachments/{file_id}/delete" not in client.get(f"/runs/{old_run}").text


def test_turkish_file_name_is_kept_and_downloaded_correctly(client, project_id):
    _, run_id, step_id = a_run(project_id)
    upload(client, run_id, step_id, PNG, "ekran görüntüsü.png")
    saved = files_of(run_id)[0]
    assert saved["filename"] == "ekran görüntüsü.png"
    r = client.get(f"/attachments/{saved['id']}")
    assert "ekran%20g%C3%B6r%C3%BCnt%C3%BCs%C3%BC.png" in r.headers["content-disposition"]
    assert "ekran görüntüsü.png" in client.get(f"/runs/{run_id}").text
    assert f"{len(PNG)} B" in client.get(f"/runs/{run_id}").text


def test_step_with_a_file_cannot_be_deleted(client, project_id):
    _, run_id, step_id = a_run(project_id)
    upload(client, run_id, step_id, PNG)
    r = client.post(f"/steps/{step_id}/delete", follow_redirects=False)
    assert "files" in r.headers["location"]
    assert len(files_of(run_id)) == 1


# --- Text files (.txt, .log) ----------------------------------------------------------------


def upload_text(browser, run_id: int, step_id: int, data: bytes, name: str):
    return browser.post(
        f"/runs/{run_id}/steps/{step_id}/attachments",
        files={"file": (name, data, "text/plain")},
        follow_redirects=False,
    )


def test_txt_is_attached_and_always_downloaded(client_as, project_id):
    _, run_id, step_id = a_run(project_id)
    r = upload_text(client_as("qa"), run_id, step_id, b"step 1 ok\nstep 2 ok\n", "run output.txt")
    assert r.headers["location"] == f"/runs/{run_id}"
    saved = files_of(run_id)[0]
    assert saved["content_type"] == "text/plain"
    assert saved["filename"] == "run output.txt"
    viewer = client_as("viewer")
    r = viewer.get(f"/attachments/{saved['id']}")
    assert r.status_code == 200
    assert r.content == b"step 1 ok\nstep 2 ok\n"
    assert r.headers["content-type"] == "text/plain; charset=utf-8"
    assert r.headers["content-disposition"].startswith("attachment")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in r.headers["content-security-policy"]
    page = viewer.get(f"/runs/{run_id}").text
    assert "run output.txt" in page
    assert f'src="/attachments/{saved["id"]}"' not in page  # no thumbnail for text


def test_log_is_attached_in_any_case(client, project_id):
    _, run_id, step_id = a_run(project_id)
    upload_text(client, run_id, step_id, b"ERROR transfer failed", "server.log")
    upload_text(client, run_id, step_id, b"ERROR transfer failed", "SERVER.LOG")
    assert [f["content_type"] for f in files_of(run_id)] == ["text/plain", "text/plain"]


def test_txt_with_a_zero_byte_is_refused(client, project_id):
    """An exe renamed to notes.txt has zero bytes: it is not text."""
    _, run_id, step_id = a_run(project_id)
    r = upload_text(client, run_id, step_id, b"MZ\x90\x00 program", "notes.txt")
    assert "Only%20PNG" in r.headers["location"] and "LOG" in r.headers["location"]
    assert files_of(run_id) == []


def test_txt_that_is_not_utf8_is_refused(client, project_id):
    _, run_id, step_id = a_run(project_id)
    r = upload_text(client, run_id, step_id, b"\xff\xfe\xfa bad", "notes.txt")
    assert "Only%20PNG" in r.headers["location"]
    assert files_of(run_id) == []


def test_txt_with_a_script_is_only_downloaded(client, project_id):
    _, run_id, step_id = a_run(project_id)
    upload_text(client, run_id, step_id, b"<script>alert(1)</script>", "evil.txt")
    r = client.get(f"/attachments/{files_of(run_id)[0]['id']}")
    assert r.headers["content-disposition"] == "attachment; filename*=UTF-8''evil.txt"
    assert r.headers["content-type"] == "text/plain; charset=utf-8"
    assert r.headers["x-content-type-options"] == "nosniff"


def test_other_text_names_are_refused(client, project_id):
    _, run_id, step_id = a_run(project_id)
    for name in ("page.html", "data.csv", "app.js"):
        r = upload_text(client, run_id, step_id, b"just some text", name)
        assert "Only%20PNG" in r.headers["location"], name
    assert files_of(run_id) == []


def test_turkish_log_is_kept_as_it_is(client, project_id):
    _, run_id, step_id = a_run(project_id)
    text = "Hata: bağlantı koptu".encode()
    upload_text(client, run_id, step_id, text, "işlem günlüğü.log")
    saved = files_of(run_id)[0]
    assert saved["filename"] == "işlem günlüğü.log"
    r = client.get(f"/attachments/{saved['id']}")
    assert r.content == text
    assert r.text == "Hata: bağlantı koptu"


def test_schema_twice_still_allows_text(project_id):
    """schema.sql replaces the type CHECK on every start; running it again must keep text allowed."""
    _, run_id, step_id = a_run(project_id)
    db.init_schema()
    db.init_schema()
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO attachments (test_run_id, test_step_id, filename, content_type, size_bytes, data)"
            " VALUES (%s, %s, %s, %s, %s, %s)",
            (run_id, step_id, "a.txt", "text/plain", 2, b"ok"),
        )
    assert files_of(run_id)[0]["content_type"] == "text/plain"
