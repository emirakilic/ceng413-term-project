"""Helpers for recording append-only audit events."""

from fastapi import Request


def actor_id(request: Request) -> int | None:
    """Return the signed-in user id set by the authentication middleware."""
    user = getattr(request.state, "user", None)
    value = user.get("id") if user else None
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def record(
    conn,
    request: Request,
    action: str,
    entity_type: str,
    entity_id: int | None,
    summary: str,
    old_value: str | None = None,
    new_value: str | None = None,
) -> None:
    """Add one event in the same transaction as the action it describes."""
    conn.execute(
        "INSERT INTO audit_log (user_id, action, entity_type, entity_id, summary, old_value, new_value) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (actor_id(request), action, entity_type, entity_id, summary, old_value, new_value),
    )
