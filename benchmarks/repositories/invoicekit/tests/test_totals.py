from decimal import Decimal

from invoicekit.models import Invoice, LineItem
from invoicekit.totals import breakdown, invoice_total, line_total


def test_line_total_simple():
    assert line_total(LineItem("A1", "Widget", "2.50", 4)) == Decimal("10.00")


def test_invoice_total_no_discount_us():
    inv = Invoice("Acme", [LineItem("A1", "Widget", "10.00", 2)])
    assert invoice_total(inv) == Decimal("21.40")


def test_breakdown_keys():
    inv = Invoice("Acme", [LineItem("A1", "Widget", "10.00", 1)])
    assert set(breakdown(inv)) == {"subtotal", "discount", "tax", "total"}
