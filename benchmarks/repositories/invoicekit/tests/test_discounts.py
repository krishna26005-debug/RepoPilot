from decimal import Decimal

import pytest

from invoicekit.discounts import InvalidDiscountCode, bulk_discount_rate, code_discount_rate


def test_small_quantity_no_bulk_discount():
    assert bulk_discount_rate(3) == Decimal("0")


def test_large_quantity_bulk_discount():
    assert bulk_discount_rate(250) == Decimal("0.10")


def test_code_case_insensitive():
    assert code_discount_rate(" welcome10 ") == Decimal("0.10")


def test_unknown_code():
    with pytest.raises(InvalidDiscountCode):
        code_discount_rate("NOPE")
