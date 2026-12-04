from decimal import Decimal

from invoicekit.models import Invoice, LineItem
from invoicekit.totals import breakdown, invoice_total


def test_eu_vip():
    inv = Invoice("Acme", [LineItem("A1", "Widget", "200.00", 1)], discount_code="VIP25", region="EU")
    assert invoice_total(inv) == Decimal("180.00")


def test_total_matches_breakdown():
    inv = Invoice("Acme", [LineItem("A1", "W", "33.33", 3)], discount_code="SPRING15", region="IN")
    assert invoice_total(inv) == breakdown(inv)["total"]
