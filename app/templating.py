"""Shared Jinja2 template setup, so every router renders pages the same way."""

from pathlib import Path

from fastapi.templating import Jinja2Templates

templates = Jinja2Templates(directory=Path(__file__).with_name("templates"))


def filesize(size: int) -> str:
    """A file size people can read: 1023 -> "1023 B", 48_000 -> "47 KB", 3_500_000 -> "3.3 MB"."""
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{round(size / 1024)} KB"
    return f"{size / (1024 * 1024):.1f} MB"


templates.env.filters["filesize"] = filesize
