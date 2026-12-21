"""Test cases of a project: list and create (FR-09), detail page and ordered steps (FR-10),
editing the title and description, links to the requirements a test covers (FR-11) and
copying a test (FR-12).

Built with the same pattern as app/routers/projects.py:
GET shows the page, POST validates the form, writes a row and redirects (303).
"""

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import audit, db
from app.status import TestStatus
from app.status_queries import counted_run_id, latest_step_counts, step_results, test_case_status
from app.templating import templates

router = APIRouter(tags=["test cases"])

TITLE_MAX = 120


def get_project(project_id: int) -> dict | None:
    """The project row, or None when there is no project with this id."""
    with db.connect() as conn:
        return conn.execute(
            "SELECT id, name FROM projects WHERE id = %s",
            (project_id,),
        ).fetchone()


def list_test_cases(project_id: int) -> list[dict]:
    """All test cases of one project, newest first, each with its status and step counts.

    The status and the counts come from app/status_queries.py (latest run of each test).
    """
    with db.connect() as conn:
        tests = conn.execute(
            "SELECT id, title, description, created_at FROM test_cases"
            " WHERE project_id = %s ORDER BY created_at DESC, id DESC",
            (project_id,),
        ).fetchall()
        for t in tests:
            t["status"] = test_case_status(conn, t["id"])
            t["steps"] = latest_step_counts(conn, t["id"])
    return tests


def status_summary(tests: list[dict]) -> dict:
    """How many tests are in each status, and the share that passed (0-100), for the summary card.

    Same idea as summary() on Emira's sprint board; it only counts statuses, it does not decide them.
    """
    counts = {status.value: 0 for status in TestStatus}
    for t in tests:
        counts[t["status"]] += 1
    total = len(tests)
    return {
        "total": total,
        "counts": counts,
        "passed_percent": round(100 * counts["passed"] / total) if total else 0,
    }


def create_test_case(project_id: int, title: str, description: str, request: Request | None = None) -> int:
    with db.connect() as conn:
        row = conn.execute(
            "INSERT INTO test_cases (project_id, title, description) VALUES (%s, %s, %s) RETURNING id",
            (project_id, title, description),
        ).fetchone()
        if request is not None:
            audit.record(
                conn, request, "create", "test_case", row["id"], f"Created test {title}", None, title
            )
    return row["id"]


@router.get("/projects/{project_id}/tests", response_class=HTMLResponse)
def test_cases_page(request: Request, project_id: int, error: str = "") -> HTMLResponse:
    if not db.is_configured():
        return templates.TemplateResponse(request, "test_cases.html", {"db_configured": False})
    project = get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404)
    tests = list_test_cases(project_id)
    return templates.TemplateResponse(
        request,
        "test_cases.html",
        {
            "db_configured": True,
            "project": project,
            "test_cases": tests,
            "summary": status_summary(tests),
            "error": error,
        },
    )


@router.post("/projects/{project_id}/tests")
def test_cases_create(
    request: Request,
    project_id: int,
    title: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
) -> RedirectResponse:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")
    if get_project(project_id) is None:
        raise HTTPException(status_code=404)
    page = f"/projects/{project_id}/tests"
    title = title.strip()
    if not title:
        return RedirectResponse(page + "?error=Title+is+required", status_code=303)
    if len(title) > TITLE_MAX:
        return RedirectResponse(page + "?error=Title+is+too+long", status_code=303)
    create_test_case(project_id, title, description.strip(), request)
    return RedirectResponse(page, status_code=303)


# ---------------------------------------------------------------------------
# Test detail page and its ordered steps (FR-10)
#
# Steps are numbered 1, 2, 3 ... in the "position" column. Every change below
# keeps those numbers without gaps, so the page can simply sort by position.
# ---------------------------------------------------------------------------


def require_db() -> None:
    """Pages that write data cannot work without a database: answer 503."""
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")


def get_test_case(conn, test_case_id: int) -> dict:
    """The test case with its project name, or 404 when it does not exist."""
    test_case = conn.execute(
        "SELECT t.id, t.project_id, t.title, t.description, p.name AS project_name"
        " FROM test_cases t JOIN projects p ON p.id = t.project_id"
        " WHERE t.id = %s",
        (test_case_id,),
    ).fetchone()
    if test_case is None:
        raise HTTPException(status_code=404, detail="Test case not found")
    return test_case


def get_step(conn, step_id: int) -> dict:
    """One step, or 404 when it does not exist."""
    step = conn.execute(
        "SELECT id, test_case_id, position FROM test_steps WHERE id = %s",
        (step_id,),
    ).fetchone()
    if step is None:
        raise HTTPException(status_code=404, detail="Step not found")
    return step


def back_to_test(test_case_id: int, error: str = "") -> RedirectResponse:
    """Go back to the test detail page, optionally with an error message."""
    url = f"/tests/{test_case_id}"
    if error:
        url += "?error=" + quote(error)
    return RedirectResponse(url, status_code=303)


@router.get("/tests/{test_case_id}", response_class=HTMLResponse)
def test_case_page(request: Request, test_case_id: int, error: str = "") -> HTMLResponse:
    require_db()
    with db.connect() as conn:
        test_case = get_test_case(conn, test_case_id)
        steps = conn.execute(
            "SELECT id, position, action, expected FROM test_steps WHERE test_case_id = %s ORDER BY position",
            (test_case_id,),
        ).fetchall()
        requirements = project_requirements(conn, test_case_id, test_case["project_id"])
        status = test_case_status(conn, test_case_id)  # status of the latest counted run
        counts = latest_step_counts(conn, test_case_id)
        # The run the status comes from (None if the test never ran or every run was
        # cancelled) and the result of each step in it, so the steps agree with the badge.
        run_id = counted_run_id(conn, test_case_id)
        latest_run = None
        if run_id is not None:
            latest_run = conn.execute(
                "SELECT id, created_at FROM test_runs WHERE id = %s", (run_id,)
            ).fetchone()
        # step_results gives one result per step, in the same order as `steps` (by position).
        for step, result in zip(steps, step_results(conn, test_case_id, run_id), strict=True):
            step["result"] = result
    return templates.TemplateResponse(
        request,
        "test_case_detail.html",
        {
            "test_case": test_case,
            "steps": steps,
            "requirements": requirements,
            "status": status,
            "counts": counts,
            "latest_run": latest_run,
            "error": error,
        },
    )


# ---------------------------------------------------------------------------
# Edit the title and description (same pattern as requirement edit in requirements.py)
# ---------------------------------------------------------------------------


@router.get("/tests/{test_case_id}/edit", response_class=HTMLResponse)
def test_case_edit_page(request: Request, test_case_id: int, error: str = "") -> HTMLResponse:
    require_db()
    with db.connect() as conn:
        test_case = get_test_case(conn, test_case_id)
    return templates.TemplateResponse(
        request, "test_case_edit.html", {"test_case": test_case, "error": error}
    )


@router.post("/tests/{test_case_id}/edit")
def test_case_edit_save(
    request: Request,
    test_case_id: int,
    title: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
) -> RedirectResponse:
    require_db()
    edit_url = f"/tests/{test_case_id}/edit"
    title = title.strip()
    description = description.strip()
    with db.connect() as conn:
        old = get_test_case(conn, test_case_id)  # 404 when the test does not exist
        if not title:
            return RedirectResponse(f"{edit_url}?error=Title+is+required", status_code=303)
        if len(title) > TITLE_MAX:
            return RedirectResponse(f"{edit_url}?error=Title+is+too+long", status_code=303)
        if (old["title"], old["description"]) == (title, description):
            return back_to_test(test_case_id)  # nothing changed: nothing to save or log
        conn.execute(
            "UPDATE test_cases SET title = %s, description = %s WHERE id = %s",
            (title, description, test_case_id),
        )
        audit.record(
            conn,
            request,
            "change",
            "test_case",
            test_case_id,
            f"Changed test {title}",
            f"{old['title']} — {old['description']}",
            f"{title} — {description}",
        )
    return back_to_test(test_case_id)


@router.post("/tests/{test_case_id}/steps")
def step_add(
    request: Request,
    test_case_id: int,
    action: Annotated[str, Form()] = "",
    expected: Annotated[str, Form()] = "",
) -> RedirectResponse:
    require_db()
    action = action.strip()
    with db.connect() as conn:
        get_test_case(conn, test_case_id)
        if not action:
            return back_to_test(test_case_id, "Step action is required")
        # The new step goes to the end: one more than the biggest position (1 if there is none).
        row = conn.execute(
            "SELECT COALESCE(MAX(position), 0) + 1 AS next FROM test_steps WHERE test_case_id = %s",
            (test_case_id,),
        ).fetchone()
        step = conn.execute(
            "INSERT INTO test_steps (test_case_id, position, action, expected) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            (test_case_id, row["next"], action, expected.strip()),
        ).fetchone()
        audit.record(
            conn,
            request,
            "create",
            "test_step",
            step["id"],
            f"Added step {row['next']} to {get_test_case(conn, test_case_id)['title']}",
            None,
            action,
        )
    return back_to_test(test_case_id)


@router.post("/steps/{step_id}/edit")
def step_edit(
    request: Request,
    step_id: int,
    action: Annotated[str, Form()] = "",
    expected: Annotated[str, Form()] = "",
) -> RedirectResponse:
    require_db()
    action = action.strip()
    with db.connect() as conn:
        step = get_step(conn, step_id)
        old = conn.execute("SELECT action, expected FROM test_steps WHERE id = %s", (step_id,)).fetchone()
        if not action:
            return back_to_test(step["test_case_id"], "Step action is required")
        conn.execute(
            "UPDATE test_steps SET action = %s, expected = %s WHERE id = %s",
            (action, expected.strip(), step_id),
        )
        if old["action"] != action or old["expected"] != expected.strip():
            audit.record(
                conn,
                request,
                "change",
                "test_step",
                step_id,
                "Changed a test step",
                f"{old['action']} — {old['expected']}",
                f"{action} — {expected.strip()}",
            )
    return back_to_test(step["test_case_id"])


@router.post("/steps/{step_id}/delete")
def step_delete(request: Request, step_id: int) -> RedirectResponse:
    require_db()
    # Both statements run in one connection, so they are saved together (one transaction).
    with db.connect() as conn:
        step = get_step(conn, step_id)
        old = conn.execute("SELECT action, expected FROM test_steps WHERE id = %s", (step_id,)).fetchone()
        # A step that already has results in a run must stay: deleting it would also delete
        # those results (ON DELETE CASCADE), and a failed test could silently turn passed.
        # Evidence files count too: deleting the step would delete them as well.
        has_results = conn.execute(
            "SELECT 1 FROM step_results WHERE test_step_id = %s"
            " UNION ALL SELECT 1 FROM attachments WHERE test_step_id = %s LIMIT 1",
            (step_id, step_id),
        ).fetchone()
        if has_results:
            return back_to_test(step["test_case_id"], "This step has results or files and cannot be deleted")
        conn.execute("DELETE FROM test_steps WHERE id = %s", (step_id,))
        audit.record(
            conn,
            request,
            "delete",
            "test_step",
            step_id,
            "Deleted a test step",
            f"{old['action']} — {old['expected']}",
            None,
        )
        # Close the gap: every step after the deleted one moves up by one.
        conn.execute(
            "UPDATE test_steps SET position = position - 1 WHERE test_case_id = %s AND position > %s",
            (step["test_case_id"], step["position"]),
        )
    return back_to_test(step["test_case_id"])


def swap_with_neighbour(request: Request, step_id: int, direction: str) -> RedirectResponse:
    """Move a step one place up or down by swapping positions with its neighbour.

    "up" looks for the step just before it, "down" for the step just after it.
    The first step cannot go up and the last step cannot go down: nothing changes then.
    """
    require_db()
    if direction == "up":
        neighbour_sql = (
            "SELECT id, position FROM test_steps WHERE test_case_id = %s AND position < %s"
            " ORDER BY position DESC LIMIT 1"
        )
    else:
        neighbour_sql = (
            "SELECT id, position FROM test_steps WHERE test_case_id = %s AND position > %s"
            " ORDER BY position LIMIT 1"
        )
    with db.connect() as conn:
        step = get_step(conn, step_id)
        neighbour = conn.execute(neighbour_sql, (step["test_case_id"], step["position"])).fetchone()
        if neighbour is not None:
            conn.execute(
                "UPDATE test_steps SET position = %s WHERE id = %s",
                (neighbour["position"], step["id"]),
            )
            audit.record(
                conn,
                request,
                "change",
                "test_step",
                step_id,
                "Changed test step order",
                str(step["position"]),
                str(neighbour["position"]),
            )
            conn.execute(
                "UPDATE test_steps SET position = %s WHERE id = %s",
                (step["position"], neighbour["id"]),
            )
    return back_to_test(step["test_case_id"])


@router.post("/steps/{step_id}/up")
def step_up(request: Request, step_id: int) -> RedirectResponse:
    return swap_with_neighbour(request, step_id, "up")


@router.post("/steps/{step_id}/down")
def step_down(request: Request, step_id: int) -> RedirectResponse:
    return swap_with_neighbour(request, step_id, "down")


# ---------------------------------------------------------------------------
# Link a test case to the requirements it covers (FR-11)
#
# The links live in test_case_requirements (one row per test + requirement pair).
# The detail page shows every requirement of the project with a checkbox;
# saving the form replaces the test's links with the boxes that are ticked.
# ---------------------------------------------------------------------------


def project_requirements(conn, test_case_id: int, project_id: int) -> list[dict]:
    """Every requirement of the project, with "linked" = True when this test covers it.

    Requirements belong to epics, and epics belong to the project, hence the JOIN.
    """
    return conn.execute(
        "SELECT r.id, r.title, e.title AS epic_title,"
        " EXISTS (SELECT 1 FROM test_case_requirements tcr"
        "         WHERE tcr.test_case_id = %s AND tcr.requirement_id = r.id) AS linked"
        " FROM requirements r JOIN epics e ON e.id = r.epic_id"
        " WHERE e.project_id = %s ORDER BY e.id, r.id",
        (test_case_id, project_id),
    ).fetchall()


@router.post("/tests/{test_case_id}/requirements")
def test_case_link_requirements(
    request: Request,
    test_case_id: int,
    requirement_id: Annotated[list[int] | None, Form()] = None,
) -> RedirectResponse:
    """Save the ticked checkboxes. No box ticked = the test covers no requirement."""
    require_db()
    chosen = set(requirement_id or [])  # a set drops duplicates
    with db.connect() as conn:
        test_case = get_test_case(conn, test_case_id)
        allowed = {r["id"] for r in project_requirements(conn, test_case_id, test_case["project_id"])}
        # Only requirements of the same project may be linked (someone could send any id by hand).
        if not chosen <= allowed:
            return back_to_test(test_case_id, "Requirement is not in this project")
        old = {
            row["requirement_id"]
            for row in conn.execute(
                "SELECT requirement_id FROM test_case_requirements WHERE test_case_id = %s", (test_case_id,)
            ).fetchall()
        }
        # Replace the old links with the new ones. Same connection = one transaction,
        # so the test is never left with half of its links.
        conn.execute("DELETE FROM test_case_requirements WHERE test_case_id = %s", (test_case_id,))
        for rid in sorted(chosen):
            conn.execute(
                "INSERT INTO test_case_requirements (test_case_id, requirement_id) VALUES (%s, %s)",
                (test_case_id, rid),
            )
        if old != chosen:
            audit.record(
                conn,
                request,
                "change",
                "test_case",
                test_case_id,
                f"Changed requirement links for {test_case['title']}",
                ", ".join(map(str, sorted(old))),
                ", ".join(map(str, sorted(chosen))),
            )
    return back_to_test(test_case_id)


# ---------------------------------------------------------------------------
# Copy a test case (FR-12)
#
# The copy gets a new title ("Copy of ..."), its own copies of the steps and the
# same requirement links. Runs and results are NOT copied: the copy has not run yet.
# ---------------------------------------------------------------------------


@router.post("/tests/{test_case_id}/copy")
def test_case_copy(request: Request, test_case_id: int) -> RedirectResponse:
    require_db()
    # Everything happens in one connection = one transaction: if any statement fails,
    # nothing is saved, so there is never a half-made copy.
    with db.connect() as conn:
        original = get_test_case(conn, test_case_id)
        title = ("Copy of " + original["title"])[:TITLE_MAX]  # stay inside the title limit
        new_id = conn.execute(
            "INSERT INTO test_cases (project_id, title, description) VALUES (%s, %s, %s) RETURNING id",
            (original["project_id"], title, original["description"]),
        ).fetchone()["id"]
        audit.record(conn, request, "create", "test_case", new_id, f"Copied {original['title']}", None, title)
        # INSERT ... SELECT: new rows for the copy, filled from the original's rows.
        conn.execute(
            "INSERT INTO test_steps (test_case_id, position, action, expected)"
            " SELECT %s, position, action, expected FROM test_steps WHERE test_case_id = %s",
            (new_id, test_case_id),
        )
        conn.execute(
            "INSERT INTO test_case_requirements (test_case_id, requirement_id)"
            " SELECT %s, requirement_id FROM test_case_requirements WHERE test_case_id = %s",
            (new_id, test_case_id),
        )
    return back_to_test(new_id)
