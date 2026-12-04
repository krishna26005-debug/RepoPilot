from decimal import Decimal

from invoicekit.models import LineItem
from invoicekit.totals import line_total


def test_exactly_100_units_gets_10_percent():
    assert line_total(LineItem("W-100", "Widget", "2.00", 100)) == Decimal("180.00")
