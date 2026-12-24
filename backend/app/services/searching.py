"""Small helpers for text search in SQL."""


def like(text: str) -> str:
    """A pattern that finds the text itself, even when it contains % or _."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"
