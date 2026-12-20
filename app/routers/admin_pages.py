"""Audit history and member administration pages.

These routes use the signed-in user loaded by the auth middleware.
Only administrators can manage members; analysts and QA can read the audit history.
"""

from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import audit, auth, db
from app.templating import templates

router = APIRouter(tags=["audit and members"])
ROLES = auth.ROLES
AUDIT_ACTIONS = ("create", "change", "delete", "run", "role", "access")
AUDIT_READ_ROLES = ("admin", "analyst", "qa")


def current_user(request: Request, allowed_roles: tuple[str, ...]) -> dict:
    """Use the active user loaded by auth middleware and enforce the page's role boundary."""
    user = getattr(request.state, "user", None)
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in required")
    if user["role"] not in allowed_roles:
        raise HTTPException(status_code=403, detail="You do not have permission to view this page")
    return user


def page_role_error(request: Request, allowed_roles: tuple[str, ...]) -> HTMLResponse | None:
    """Use the same readable 403 page as the rest of the app for protected GET pages."""
    user = getattr(request.state, "user", None)
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in required")
    if user["role"] not in allowed_roles:
        return templates.TemplateResponse(request, "forbidden.html", {"role": user["role"]}, status_code=403)
    return None


def require_database() -> None:
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Database is not configured")


@router.get("/audit", response_class=HTMLResponse)
def audit_page(
    request: Request,
    q: str = "",
    user_id: str = "",
    action: str = "",
    page: int = 1,
) -> HTMLResponse:
    require_database()
    denied = page_role_error(request, AUDIT_READ_ROLES)
    if denied:
        return denied
    q = q.strip()[:120]
    page = max(1, page)
    try:
        selected_user = int(user_id) if user_id else None
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid user id") from None
    selected_action = action if action in AUDIT_ACTIONS else ""

    with db.connect() as conn:
        people = conn.execute("SELECT id, name, email FROM users ORDER BY lower(name), id").fetchall()
        pattern = f"%{q}%" if q else None
        filters = (
            selected_user,
            selected_user,
            selected_action,
            selected_action,
            pattern,
            *([pattern] * 7),
        )
        total = conn.execute(
            """SELECT count(*) AS n FROM audit_log a LEFT JOIN users u ON u.id = a.user_id
            WHERE (%s::int IS NULL OR a.user_id = %s::int)
              AND (%s::text = '' OR a.action = %s::text)
              AND (%s::text IS NULL OR (a.summary ILIKE %s::text OR a.entity_type ILIKE %s::text
                OR COALESCE(a.old_value, '') ILIKE %s::text OR COALESCE(a.new_value, '') ILIKE %s::text
                OR COALESCE(u.name, '') ILIKE %s::text OR COALESCE(u.email, '') ILIKE %s::text))""",
            filters,
        ).fetchone()["n"]
        rows = conn.execute(
            "SELECT a.id, a.at, a.user_id, u.name AS user_name, u.email, a.action, "
            "a.entity_type, a.entity_id, a.summary, a.old_value, a.new_value "
            """FROM audit_log a LEFT JOIN users u ON u.id = a.user_id
            WHERE (%s::int IS NULL OR a.user_id = %s::int)
              AND (%s::text = '' OR a.action = %s::text)
              AND (%s::text IS NULL OR (a.summary ILIKE %s::text OR a.entity_type ILIKE %s::text
                OR COALESCE(a.old_value, '') ILIKE %s::text OR COALESCE(a.new_value, '') ILIKE %s::text
                OR COALESCE(u.name, '') ILIKE %s::text OR COALESCE(u.email, '') ILIKE %s::text))
            ORDER BY a.at DESC, a.id DESC LIMIT %s OFFSET %s""",
            (*filters, 50, (page - 1) * 50),
        ).fetchall()

    pages = max(1, (total + 49) // 50)
    query = {"q": q, "user_id": user_id, "action": selected_action}
    return templates.TemplateResponse(
        request,
        "audit.html",
        {
            "entries": rows,
            "people": people,
            "actions": AUDIT_ACTIONS,
            "q": q,
            "selected_user": user_id,
            "selected_action": selected_action,
            "page": page,
            "pages": pages,
            "total": total,
            "previous_url": "?" + urlencode({**query, "page": page - 1}),
            "next_url": "?" + urlencode({**query, "page": page + 1}),
        },
    )


@router.get("/members", response_class=HTMLResponse)
def members_page(request: Request, error: str = "", saved: bool = False) -> HTMLResponse:
    require_database()
    denied = page_role_error(request, ("admin",))
    if denied:
        return denied
    with db.connect() as conn:
        members = conn.execute(
            "SELECT u.id, u.name, u.email, u.role, u.active, u.created_at, "
            "max(a.at) FILTER (WHERE a.action = 'access' AND a.summary = 'Signed in') AS last_seen "
            "FROM users u LEFT JOIN audit_log a ON a.user_id = u.id "
            "GROUP BY u.id ORDER BY u.active DESC, lower(u.name), u.id"
        ).fetchall()
    return templates.TemplateResponse(
        request,
        "members.html",
        {"members": members, "roles": ROLES, "error": error, "saved": saved},
    )


@router.post("/members/{member_id}/role")
def member_change_role(
    request: Request,
    member_id: int,
    role: Annotated[str, Form()] = "",
) -> RedirectResponse:
    require_database()
    if role not in ROLES:
        return RedirectResponse("/members?error=Invalid+role", status_code=303)
    with db.connect() as conn:
        actor = current_user(request, ("admin",))
        if actor["id"] == member_id:
            return RedirectResponse("/members?error=You+cannot+change+your+own+role", status_code=303)
        target = conn.execute(
            "SELECT id, name, role FROM users WHERE id = %s AND active = TRUE", (member_id,)
        ).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="Active member not found")
        if target["role"] == "admin" and role != "admin":
            admins = conn.execute(
                "SELECT count(*) AS n FROM users WHERE active = TRUE AND role = 'admin'"
            ).fetchone()["n"]
            if admins <= 1:
                return RedirectResponse("/members?error=Keep+at+least+one+active+admin", status_code=303)
        if target["role"] != role:
            conn.execute("UPDATE users SET role = %s WHERE id = %s", (role, member_id))
            audit.record(
                conn,
                request,
                "role",
                "user",
                member_id,
                f"Changed the role of {target['name']}",
                target["role"],
                role,
            )
    return RedirectResponse("/members?saved=true", status_code=303)


@router.post("/members/{member_id}/active")
def member_set_active(
    request: Request,
    member_id: int,
    active: Annotated[str, Form()] = "",
) -> RedirectResponse:
    require_database()
    if active not in ("true", "false"):
        return RedirectResponse("/members?error=Invalid+account+state", status_code=303)
    new_active = active == "true"
    with db.connect() as conn:
        actor = current_user(request, ("admin",))
        if actor["id"] == member_id and not new_active:
            return RedirectResponse("/members?error=You+cannot+deactivate+your+own+account", status_code=303)
        target = conn.execute(
            "SELECT id, name, role, active FROM users WHERE id = %s", (member_id,)
        ).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="Member not found")
        if target["active"] and target["role"] == "admin" and not new_active:
            admins = conn.execute(
                "SELECT count(*) AS n FROM users WHERE active = TRUE AND role = 'admin'"
            ).fetchone()["n"]
            if admins <= 1:
                return RedirectResponse("/members?error=Keep+at+least+one+active+admin", status_code=303)
        if target["active"] != new_active:
            conn.execute("UPDATE users SET active = %s WHERE id = %s", (new_active, member_id))
            state = "active" if new_active else "inactive"
            old_state = "active" if target["active"] else "inactive"
            audit.record(
                conn,
                request,
                "access",
                "user",
                member_id,
                f"Set {target['name']} to {state}",
                old_state,
                state,
            )
    return RedirectResponse("/members?saved=true", status_code=303)


@router.post("/members")
def member_create(
    request: Request,
    name: Annotated[str, Form()] = "",
    email: Annotated[str, Form()] = "",
    role: Annotated[str, Form()] = "viewer",
    initial_password: Annotated[str, Form()] = "",
) -> RedirectResponse:
    require_database()
    name = name.strip()
    email = email.strip().lower()
    if not name or len(name) > 80:
        return RedirectResponse(
            "/members?error=Name+is+required+and+must+be+at+most+80+characters", status_code=303
        )
    local, separator, domain = email.rpartition("@")
    if (
        not separator
        or not local
        or "." not in domain
        or len(email) > 254
        or any(character.isspace() for character in email)
    ):
        return RedirectResponse("/members?error=Enter+a+valid+email", status_code=303)
    if role not in ROLES:
        return RedirectResponse("/members?error=Invalid+role", status_code=303)
    if not 12 <= len(initial_password) <= 256:
        return RedirectResponse(
            "/members?error=Initial+password+must+be+12+to+256+characters", status_code=303
        )

    with db.connect() as conn:
        current_user(request, ("admin",))
        row = conn.execute(
            "INSERT INTO users (name, email, password_hash, role) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (email) DO NOTHING RETURNING id",
            (name, email, auth.hash_password(initial_password), role),
        ).fetchone()
        if row is None:
            return RedirectResponse(
                "/members?error=An+account+with+that+email+already+exists", status_code=303
            )
        audit.record(conn, request, "role", "user", row["id"], f"Added member {name}", None, role)
    return RedirectResponse("/members?saved=true", status_code=303)
