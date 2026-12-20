"""Sprint progress: how many requirements of a sprint were verified at the end of each day.

Nothing new is stored. The numbers are calculated from the run history that already
exists, with the same rules as every other page (app/status.py, app/status_queries.py):

  - a test's status on a day = the status of its latest counted run started before
    that day ended (cancelled runs never count; no run yet = not_run)
  - a requirement is verified on that day when all its tests had passed

Limits (also in PRODUCT.md):
  - The requirements are the ones in the sprint now, with the tests linked to them now.
  - A run counts from the moment it was started, with the results it has now.
"""

from datetime import date, datetime, time, timedelta, timezone

from app.status import RequirementStatus, TestStatus, requirement_status
from app.status_queries import run_history

# Türkiye uses UTC+3 all year, so a fixed offset is enough (no time zone database needed).
LOCAL_TIME = timezone(timedelta(hours=3))

# A sprint lasts a few weeks. A wrong start date must not make a chart with years of days.
MAX_DAYS = 92


# --- Pure helpers (no database, unit tested directly) -----------------------------


def local_today() -> date:
    """Today's date in Türkiye (the server itself runs on UTC)."""
    return datetime.now(LOCAL_TIME).date()


def sprint_days(start: date | None, end: date | None, today: date) -> list[date]:
    """Every day from the sprint's start to its end, never after today.

    No start date or a start in the future gives no days. At most MAX_DAYS (the last ones).
    """
    last = min(end, today) if end else today
    if start is None or start > last:
        return []
    count = min((last - start).days + 1, MAX_DAYS)
    first = last - timedelta(days=count - 1)
    return [first + timedelta(days=i) for i in range(count)]


def end_of_day(day: date) -> datetime:
    """The moment the day ends in Türkiye (midnight at the start of the next day)."""
    return datetime.combine(day + timedelta(days=1), time(), tzinfo=LOCAL_TIME)


def status_at(history: list[tuple], moment: datetime) -> TestStatus:
    """A test's status at a moment, from its history: (started at, status), oldest first."""
    status = TestStatus.NOT_RUN
    for started_at, run_status in history:
        if started_at >= moment:
            break
        status = run_status
    return status


def verified_per_day(days: list[date], requirement_tests: list[list[int]], histories: dict) -> list[dict]:
    """One row per day: {"day", "verified", "total"}.

    requirement_tests has one list per requirement: the ids of the tests linked to it.
    histories maps a test id to its history (see status_at).
    """
    rows = []
    for day in days:
        moment = end_of_day(day)
        verified = sum(
            1
            for tests in requirement_tests
            if requirement_status(status_at(histories[t], moment) for t in tests)
            is RequirementStatus.VERIFIED
        )
        rows.append({"day": day, "verified": verified, "total": len(requirement_tests)})
    return rows


# --- Database access ----------------------------------------------------------------


def sprint_progress(conn, sprint_id: int, start: date | None, end: date | None, today: date) -> list[dict]:
    """Verified requirements of the sprint at the end of each day (see verified_per_day)."""
    days = sprint_days(start, end, today)
    if not days:
        return []
    # One row per (requirement, linked test); LEFT JOIN keeps requirements without tests.
    rows = conn.execute(
        """
        SELECT sr.requirement_id, tcr.test_case_id
        FROM sprint_requirements sr
        LEFT JOIN test_case_requirements tcr ON tcr.requirement_id = sr.requirement_id
        WHERE sr.sprint_id = %s
        ORDER BY sr.requirement_id
        """,
        (sprint_id,),
    ).fetchall()
    tests_of: dict[int, list[int]] = {}
    for row in rows:
        tests = tests_of.setdefault(row["requirement_id"], [])
        if row["test_case_id"] is not None:
            tests.append(row["test_case_id"])
    # Each test's history is read once, even when several requirements share the test.
    histories = {t: run_history(conn, t) for tests in tests_of.values() for t in tests}
    return verified_per_day(days, list(tests_of.values()), histories)
