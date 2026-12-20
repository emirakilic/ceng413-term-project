"""Sign in (/login) and sign out (/logout). The rules themselves are in app/auth.py."""

import psycopg
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import audit, auth, db
from app.templating import templates

router = APIRouter(tags=["sign in"])

WRONG = "Wrong email or password"  # one message for both cases: it must not say which one was wrong


def is_https(request: Request) -> bool:
    """True behind VibeHub's HTTPS proxy too (it passes the original scheme in a header)."""
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"


def login_page(
    request: Request, next_url: str, error: str = "", email: str = "", status: int = 200
) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "login.html",
        {"bare": True, "next": next_url, "error": error, "email": email},
        status_code=status,
    )


@router.get("/login", response_class=HTMLResponse)
def login_form(request: Request, next: str = "/") -> HTMLResponse:  # noqa: A002 - the query name is "next"
    return login_page(request, auth.safe_next(next))


@router.post("/login")
def login_submit(
    request: Request,
    email: str = Form(""),
    password: str = Form(""),
    next: str = Form("/"),  # noqa: A002
):
    next_url = auth.safe_next(next)
    if not db.is_configured():
        return login_page(request, next_url, "Sign-in needs the database", email, status=503)
    try:
        with db.connect() as conn:
            user = auth.check_sign_in(conn, email, password)
            if user is None:
                audit.record(conn, request, "access", "user", None, "Failed sign-in")
            else:
                request.state.user = user
                audit.record(conn, request, "access", "user", user["id"], "Signed in")
    except psycopg.Error:
        return login_page(request, next_url, "The database is not reachable, try again", email, status=503)
    if user is None:
        return login_page(request, next_url, WRONG, email, status=400)
    response = RedirectResponse(next_url, status_code=303)
    response.set_cookie(
        auth.SESSION_COOKIE,
        auth.make_session(user["id"]),
        max_age=auth.SESSION_HOURS * 3600,
        httponly=True,
        samesite="lax",
        secure=is_https(request),
        path="/",
    )
    return response


@router.post("/logout")
def logout(request: Request) -> RedirectResponse:
    if db.is_configured():
        with db.connect() as conn:
            user = getattr(request.state, "user", None)
            if user is not None:
                audit.record(conn, request, "access", "user", user["id"], "Signed out")
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(auth.SESSION_COOKIE, path="/")
    return response
