from datetime import date

from invoicekit.dates import is_overdue


def test_not_overdue_on_due_date():
    assert is_overdue(date(2024, 5, 31), date(2024, 5, 31)) is False
