"""Pages show times in Türkiye time (UTC+3); the database keeps them in UTC."""

from datetime import UTC, datetime

from app import db
from app.templating import local
from tests.conftest import make_user
from tests.factories import make_test, run

MORNING = "2026-12-22 10:00:00+00"  # 13:00 in Türkiye
LATE_EVENING = "2026-12-22 22:30:00+00"  # 01:30 on the next day in Türkiye


def test_local_moves_a_late_utc_evening_to_the_next_day():
    shown = local(datetime(2026, 12, 22, 22, 30, tzinfo=UTC))
    assert shown.strftime("%Y-%m-%d %H:%M") == "2026-12-23 01:30"


def test_local_keeps_none():
    assert local(None) is None


def test_audit_log_shows_local_time(client):
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO audit_log (at, action, entity_type, summary) VALUES (%s, 'change', 'user', 'Event')",
            (MORNING,),
        )
    page = client.get("/audit").text
    assert "2026-12-22 13:00:00" in page
    assert 'datetime="2026-12-22T13:00:00+03:00"' in page
    assert "10:00:00" not in page


def test_run_history_and_test_pages_show_local_time(client, project_id):
    test_id = make_test(project_id)
    run_id = run(test_id, "passed", at=MORNING)
    for path in (f"/runs/{run_id}", f"/tests/{test_id}/history", f"/tests/{test_id}"):
        page = client.get(path).text
        assert "2026-12-22 13:00" in page, path
        assert "2026-12-22 10:00" not in page, path


def test_members_page_shows_last_seen_in_local_time(client):
    user_id = make_user("qa")
    with db.connect() as conn:  # "last seen" is the newest "Signed in" row in the audit log
        conn.execute(
            "INSERT INTO audit_log (at, user_id, action, entity_type, summary)"
            " VALUES (%s, %s, 'access', 'user', 'Signed in')",
            (MORNING, user_id),
        )
    page = client.get("/members").text
    assert "2026-12-22 13:00" in page
    assert "2026-12-22 10:00" not in page


def test_created_dates_use_the_local_day(client, project_id):
    test_id = make_test(project_id)
    with db.connect() as conn:
        conn.execute("UPDATE projects SET created_at = %s WHERE id = %s", (LATE_EVENING, project_id))
        conn.execute("UPDATE test_cases SET created_at = %s WHERE id = %s", (LATE_EVENING, test_id))
    for path in ("/projects", f"/projects/{project_id}/tests"):
        page = client.get(path).text
        assert "2026-12-23" in page, path
        assert "2026-12-22" not in page, path
