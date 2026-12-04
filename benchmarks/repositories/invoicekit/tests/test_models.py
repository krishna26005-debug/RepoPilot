import pytest

from invoicekit.models import Invoice, LineItem


def test_quantity_must_be_positive():
    with pytest.raises(ValueError):
        LineItem("A1", "Widget", "1.00", 0)


def test_unknown_region_rejected():
    with pytest.raises(ValueError):
        Invoice("Acme", region="MARS")


def test_add_item():
    inv = Invoice("Acme")
    inv.add_item(LineItem("A1", "Widget", "1.00"))
    assert len(inv.items) == 1
