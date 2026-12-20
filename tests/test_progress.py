"""Sprint progress (app/progress.py): verified requirements at the end of each day."""

from datetime import date, datetime, timedelta

from app import db
from app.progress import LOCAL_TIME, MAX_DAYS, end_of_day, sprint_days, sprint_progress, status_at
from app.status import TestStatus
from tests.factories import cancel, make_requirement, make_test, run


def at(day: date, hour: int) -> datetime:
    """A moment on a day, in Türkiye time."""
    return datetime(day.year, day.month, day.day, hour, tzinfo=LOCAL_TIME)


D1, D2, D3 = date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16)


# --- Pure helpers --------------------------------------------------------------------


def test_sprint_days_from_start_to_end():
    assert sprint_days(D1, D3, today=date(2026, 12, 20)) == [D1, D2, D3]


def test_sprint_days_stop_at_today():
    assert sprint_days(D1, date(2026, 12, 31), today=D2) == [D1, D2]


def test_sprint_days_without_end_date_run_until_today():
    assert sprint_days(D1, None, today=D3) == [D1, D2, D3]


def test_no_days_before_the_sprint_starts_or_without_a_start():
    assert sprint_days(D3, None, today=D1) == []
    assert sprint_days(None, D3, today=D3) == []


def test_sprint_days_are_capped():
    days = sprint_days(date(2020, 1, 1), None, today=D3)
    assert len(days) == MAX_DAYS
    assert days[-1] == D3


def test_end_of_day_is_local_midnight():
    assert end_of_day(D1) == at(D2, 0)


def test_status_at_uses_the_last_run_before_the_moment():
    history = [(at(D1, 10), TestStatus.FAILED), (at(D2, 10), TestStatus.PASSED)]
    assert status_at(history, at(D1, 9)) is TestStatus.NOT_RUN
    assert status_at(history, end_of_day(D1)) is TestStatus.FAILED
    assert status_at(history, end_of_day(D2)) is TestStatus.PASSED
    assert status_at([], end_of_day(D2)) is TestStatus.NOT_RUN


# --- From the database ---------------------------------------------------------------


def make_sprint(project_id: int, *requirement_ids: int) -> int:
    with db.connect() as conn:
        sprint_id = conn.execute(
            "INSERT INTO sprints (project_id, name, state) VALUES (%s, 'Sprint 1', 'active') RETURNING id",
            (project_id,),
        ).fetchone()["id"]
        for requirement_id in requirement_ids:
            conn.execute(
                "INSERT INTO sprint_requirements (sprint_id, requirement_id) VALUES (%s, %s)",
                (sprint_id, requirement_id),
            )
    return sprint_id


def progress(sprint_id: int) -> list[tuple]:
    with db.connect() as conn:
        rows = sprint_progress(conn, sprint_id, D1, D3, today=D3)
    return [(r["day"], r["verified"], r["total"]) for r in rows]


def test_progress_follows_the_run_history(project_id):
    limit = make_requirement(project_id, "Daily limit")
    login = make_requirement(project_id, "Login")
    make_requirement(project_id, "Not in the sprint")
    limit_test = make_test(project_id, steps=1, requirement_id=limit)
    login_test = make_test(project_id, steps=1, requirement_id=login)
    sprint_id = make_sprint(project_id, limit, login)

    run(limit_test, "failed", at=at(D1, 10))  # day 1: limit failed, login not run
    run(limit_test, "passed", at=at(D2, 10))  # day 2: limit verified
    run(login_test, "passed", at=at(D3, 23))  # day 3, late evening: login verified too

    assert progress(sprint_id) == [(D1, 0, 2), (D2, 1, 2), (D3, 2, 2)]


def test_progress_ignores_cancelled_runs(project_id):
    req = make_requirement(project_id)
    tc = make_test(project_id, steps=1, requirement_id=req)
    sprint_id = make_sprint(project_id, req)
    run(tc, "passed", at=at(D1, 10))
    cancel(run(tc, "failed", at=at(D2, 10)))
    assert progress(sprint_id) == [(D1, 1, 1), (D2, 1, 1), (D3, 1, 1)]


def test_requirement_without_tests_is_never_verified(project_id):
    req = make_requirement(project_id)
    sprint_id = make_sprint(project_id, req)
    assert progress(sprint_id) == [(D1, 0, 1), (D2, 0, 1), (D3, 0, 1)]


def test_requirement_needs_all_its_tests_passed(project_id):
    req = make_requirement(project_id)
    first = make_test(project_id, steps=1, requirement_id=req)
    second = make_test(project_id, steps=1, requirement_id=req)
    sprint_id = make_sprint(project_id, req)
    run(first, "passed", at=at(D1, 10))
    run(second, "passed", at=at(D3, 10))
    assert progress(sprint_id) == [(D1, 0, 1), (D2, 0, 1), (D3, 1, 1)]


def test_empty_sprint_and_future_sprint(project_id):
    sprint_id = make_sprint(project_id)
    assert progress(sprint_id) == [(D1, 0, 0), (D2, 0, 0), (D3, 0, 0)]
    with db.connect() as conn:
        assert sprint_progress(conn, sprint_id, D3 + timedelta(days=1), None, today=D3) == []


# --- On the overview page -------------------------------------------------------------


def test_overview_shows_the_progress_chart(client, project_id):
    req = make_requirement(project_id)
    tc = make_test(project_id, steps=1, requirement_id=req)
    sprint_id = make_sprint(project_id, req)
    run(tc, "passed")
    with db.connect() as conn:
        conn.execute("UPDATE sprints SET start_date = CURRENT_DATE - 2 WHERE id = %s", (sprint_id,))

    page = client.get("/").text
    assert 'class="spark"' in page
    assert "1 of 1 verified" in page  # today
    assert "0 of 1 verified" in page  # the days before the run
    assert "verified at the end of each day" in page


def test_overview_has_no_chart_for_an_empty_sprint(client, project_id):
    make_sprint(project_id)
    assert 'class="spark"' not in client.get("/").text
