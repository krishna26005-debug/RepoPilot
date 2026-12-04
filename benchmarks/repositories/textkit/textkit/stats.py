"""Reading statistics."""

import math
import re

_WORD = re.compile(r"[A-Za-z0-9']+")


def words(text: str):
    return _WORD.findall(text)


def word_count(text: str) -> int:
    return len(words(text))


def average_word_length(text: str) -> float:
    """Mean word length in characters; 0.0 for text without words."""
    ws = words(text)
    if not ws:
        return 0.0
    return sum(len(w) for w in ws) / len(ws)


def reading_time_minutes(text: str, wpm: int = 200) -> int:
    """Whole minutes needed to read the text, rounded up (0 for empty text)."""
    if wpm <= 0:
        raise ValueError("wpm must be positive")
    count = word_count(text)
    return math.ceil(count / wpm)
