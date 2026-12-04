"""Payment terms and due dates."""

from datetime import date, timedelta

DEFAULT_TERMS_DAYS = 30


def due_date(issue_date: date, terms_days: int = DEFAULT_TERMS_DAYS) -> date:
    if terms_days < 0:
        raise ValueError("terms_days cannot be negative")
    return issue_date + timedelta(days=terms_days)


def is_overdue(due: date, today: date) -> bool:
    """An invoice is overdue only after its due date has passed."""
    return today > due


def days_overdue(due: date, today: date) -> int:
    return max(0, (today - due).days)
