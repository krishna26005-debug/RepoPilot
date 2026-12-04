import pytest

from invoicekit.models import LineItem


def test_negative_price_rejected():
    with pytest.raises(ValueError):
        LineItem("X1", "Adjustment", "-5.00", 1)
