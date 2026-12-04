from invoicekit.formatting import render_invoice
from invoicekit.models import Invoice, LineItem


def test_render_contains_total():
    inv = Invoice("Acme", [LineItem("A1", "Widget", "10.00", 1)])
    text = render_invoice(inv)
    assert "INVOICE for Acme" in text
    assert "TOTAL" in text
