"""Shared Jinja2 template setup, so every router renders pages the same way."""

from datetime import datetime
from pathlib import Path

from fastapi.templating import Jinja2Templates

from app.progress import LOCAL_TIME

templates = Jinja2Templates(directory=Path(__file__).with_name("templates"))


def filesize(size: int) -> str:
    """A file size people can read: 1023 -> "1023 B", 48_000 -> "47 KB", 3_500_000 -> "3.3 MB"."""
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{round(size / 1024)} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def local(value: datetime | None) -> datetime | None:
    """The same moment in Türkiye time (UTC+3). The database and the server use UTC."""
    return value.astimezone(LOCAL_TIME) if value else None


templates.env.filters["filesize"] = filesize
templates.env.filters["local"] = local
