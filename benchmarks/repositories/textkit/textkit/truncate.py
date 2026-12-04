"""Truncation helpers."""


def truncate(text: str, limit: int, suffix: str = "...") -> str:
    """Shorten text so the result (including suffix) is at most `limit` characters."""
    if limit < len(suffix):
        raise ValueError("limit must be at least the suffix length")
    if len(text) <= limit:
        return text
    return text[: limit - len(suffix)].rstrip() + suffix
