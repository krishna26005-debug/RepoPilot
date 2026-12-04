from datetime import date

from invoicekit.dates import days_overdue, is_overdue


def test_overdue_next_day():
    assert is_overdue(date(2024, 5, 31), date(2024, 6, 1)) is True


def test_not_overdue_before():
    assert is_overdue(date(2024, 5, 31), date(2024, 5, 30)) is False


def test_days_overdue_zero_on_due_date():
    assert days_overdue(date(2024, 5, 31), date(2024, 5, 31)) == 0


def test_not_overdue_on_due_date_other_month():
    assert is_overdue(date(2024, 2, 29), date(2024, 2, 29)) is False
