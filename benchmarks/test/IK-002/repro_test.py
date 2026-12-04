from decimal import Decimal

from invoicekit.models import Invoice, LineItem
from invoicekit.totals import invoice_total


def test_tax_after_discount():
    inv = Invoice("Acme", [LineItem("A1", "Widget", "100.00", 1)], discount_code="WELCOME10")
    assert invoice_total(inv) == Decimal("96.30")
