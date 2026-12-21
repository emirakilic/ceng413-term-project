"""Sign-in, sessions and role permissions.

How it works, in four parts:

1. Passwords are never stored. We store a scrypt hash with a random salt for each user
   ("scrypt$<salt>$<hash>"). At sign-in the typed password is hashed with the same salt
   and the two hashes are compared with hmac.compare_digest (takes the same time
   whether the first or the last byte differs, so timing tells an attacker nothing).

2. After a correct sign-in the browser gets a cookie "<user id>.<time>.<signature>".
   The signature is an HMAC of "<user id>.<time>" with SESSION_SECRET, so the cookie
   cannot be changed (to another user id, or a later time) without the secret.
   The cookie is HttpOnly (JavaScript cannot read it), SameSite=Lax (another site
   cannot send our forms with it) and Secure on HTTPS. It is valid for SESSION_HOURS.

3. On every request the middleware in app/main.py reads the cookie, checks the
   signature and loads the user. An inactive user is signed out at once.
   No valid cookie -> redirect to /login. /healthz and /readyz stay open.

4. Every form (POST) is checked against PERMISSIONS below, on the server.
   A role that is not allowed gets 403, even if it sends the form by hand.
   Reading (GET) is open to every signed-in role.

SESSION_SECRET, ADMIN_EMAIL and ADMIN_PASSWORD come from environment variables;
none of them is ever written in the code.
"""

import hashlib
import hmac
import logging
import os
import re
import secrets
import time

log = logging.getLogger("tracker")

ROLES = ("admin", "analyst", "qa", "viewer")
SESSION_COOKIE = "pebble_session"
SESSION_HOURS = 12
HEX_SIGNATURE = re.compile(r"[0-9a-f]{64}")

# scrypt cost settings (about 16 MB of memory and a few hundredths of a second per hash).
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1

# Without SESSION_SECRET (for example on a laptop) a random secret is made at start-up.
# It is still secret, but sessions end when the app restarts. On VibeHub it is set.
_fallback_secret = secrets.token_hex(32)


# --- Passwords ----------------------------------------------------------------------


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored.split("$")
        salt, expected = bytes.fromhex(salt_hex), bytes.fromhex(digest_hex)
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    digest = hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P)
    return hmac.compare_digest(digest, expected)


# Made once at start-up: an unknown e-mail is checked against this hash, so it costs
# exactly one scrypt, the same as a known e-mail with a wrong password.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


# --- Session cookie --------------------------------------------------------------------


def session_secret() -> bytes:
    return os.environ.get("SESSION_SECRET", "").encode() or _fallback_secret.encode()


def _signature(payload: str) -> str:
    return hmac.new(session_secret(), payload.encode(), hashlib.sha256).hexdigest()


def make_session(user_id: int, now: float | None = None) -> str:
    payload = f"{user_id}.{int(now if now is not None else time.time())}"
    return f"{payload}.{_signature(payload)}"


def read_session(cookie: str | None, now: float | None = None) -> int | None:
    """The user id in a valid, unexpired cookie; None for anything else."""
    if not cookie:
        return None
    parts = cookie.split(".")
    # Only plain digits and a 64-character hex signature; anything else (other letters,
    # non-English characters) is refused here, before it reaches compare_digest.
    if len(parts) != 3 or not (parts[0].isascii() and parts[0].isdigit()):
        return None
    if not (parts[1].isascii() and parts[1].isdigit()) or not HEX_SIGNATURE.fullmatch(parts[2]):
        return None
    payload = f"{parts[0]}.{parts[1]}"
    if not hmac.compare_digest(parts[2], _signature(payload)):
        return None
    age = (now if now is not None else time.time()) - int(parts[1])
    if age < 0 or age > SESSION_HOURS * 3600:
        return None
    return int(parts[0])


def safe_next(target: str | None) -> str:
    """Where to go after signing in: only a path on this site, never another site."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return "/"


# --- Users in the database ----------------------------------------------------------------


def load_user(conn, user_id: int) -> dict | None:
    """The user if they exist and are active, else None."""
    return conn.execute(
        "SELECT id, name, email, role FROM users WHERE id = %s AND active", (user_id,)
    ).fetchone()


def check_sign_in(conn, email: str, password: str) -> dict | None:
    """The active user with this e-mail and password, else None (no hint which one was wrong)."""
    row = conn.execute(
        "SELECT id, name, email, role, password_hash FROM users WHERE email = %s AND active",
        (email.strip().lower(),),
    ).fetchone()
    if row is None:
        # Check against the dummy hash anyway, so an unknown e-mail takes as long as a
        # wrong password (one scrypt each) and the time does not tell which e-mails exist.
        verify_password(password, _DUMMY_HASH)
        return None
    if not verify_password(password, row["password_hash"]):
        return None
    return {k: row[k] for k in ("id", "name", "email", "role")}


def ensure_first_admin(conn) -> None:
    """Create the first admin from ADMIN_EMAIL and ADMIN_PASSWORD, once.

    Does nothing when the variables are not set or a user with that e-mail already
    exists (so a restart never changes the admin's password back).
    """
    email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    password = os.environ.get("ADMIN_PASSWORD", "")
    if not email or not password:
        return
    created = conn.execute(
        "INSERT INTO users (name, email, password_hash, role) VALUES (%s, %s, %s, 'admin')"
        " ON CONFLICT (email) DO NOTHING RETURNING id",
        ("Admin", email, hash_password(password)),
    ).fetchone()
    if created:
        log.info("auth: first admin created")


# --- Permissions (who may send which form) ---------------------------------------------

PLAN = {"admin", "analyst"}  # projects, sprints, epics, requirements
WRITE_TESTS = {"admin", "analyst", "qa"}  # test cases and their steps and links
RUN_TESTS = {"admin", "qa"}  # start a run, enter results
ADMIN = {"admin"}  # deleting
EVERYONE = set(ROLES)

# (path pattern, roles allowed to POST to it). The first pattern that matches decides.
PERMISSIONS = [
    (r"/logout", EVERYONE),
    (r"/projects", PLAN),
    (r"/projects/\d+/(edit|archive|unarchive)", PLAN),
    (r"/projects/\d+/sprints", PLAN),
    (r"/sprints/\d+/(requirements|state)", PLAN),
    (r"/sprints/\d+/requirements/\d+/remove", PLAN),
    (r"/projects/\d+/epics", PLAN),
    (r"/epics/\d+/(edit|requirements)", PLAN),
    (r"/requirements/\d+/edit", PLAN),
    (r"/projects/\d+/tests", WRITE_TESTS),
    (r"/tests/\d+/(steps|requirements|copy|edit)", WRITE_TESTS),
    (r"/steps/\d+/(edit|up|down)", WRITE_TESTS),
    (r"/steps/\d+/delete", ADMIN),
    (r"/tests/\d+/runs", RUN_TESTS),
    (r"/runs/\d+", RUN_TESTS),
    (r"/runs/\d+/steps/\d+/attachments", RUN_TESTS),
    (r"/attachments/\d+/delete", ADMIN),
    (r"/members", ADMIN),
    (r"/members/\d+/(role|active)", ADMIN),
]


def roles_allowed(path: str) -> set[str]:
    """Roles that may POST to this path. A path not in the list is admin-only."""
    for pattern, roles in PERMISSIONS:
        if re.fullmatch(pattern, path):
            return roles
    return ADMIN


def may_post(role: str, path: str) -> bool:
    return role in roles_allowed(path)
