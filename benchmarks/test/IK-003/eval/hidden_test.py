from decimal import Decimal

import pytest

from invoicekit.models import LineItem


def test_zero_price_allowed():
    assert LineItem("S1", "Sample", "0", 1).unit_price == Decimal("0")


def test_small_negative_decimal_rejected():
    with pytest.raises(ValueError):
        LineItem("X2", "Adj", Decimal("-0.01"), 3)
