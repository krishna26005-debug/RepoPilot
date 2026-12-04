from decimal import Decimal

from invoicekit.models import Invoice, LineItem
from invoicekit.totals import invoice_total


def test_uk_invoice_total():
    inv = Invoice("Acme UK", [LineItem("A1", "Widget", "100.00", 1)], region="UK")
    assert invoice_total(inv) == Decimal("120.00")
