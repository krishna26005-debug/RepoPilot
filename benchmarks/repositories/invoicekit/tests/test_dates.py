from datetime import date

import pytest

from invoicekit.dates import days_overdue, due_date, is_overdue


def test_due_date_default_terms():
    assert due_date(date(2024, 1, 1)) == date(2024, 1, 31)


def test_negative_terms():
    with pytest.raises(ValueError):
        due_date(date(2024, 1, 1), -1)


def test_clearly_overdue():
    assert is_overdue(date(2024, 1, 1), date(2024, 2, 1))


def test_days_overdue_not_negative():
    assert days_overdue(date(2024, 3, 1), date(2024, 2, 1)) == 0
