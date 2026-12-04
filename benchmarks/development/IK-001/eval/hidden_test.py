from decimal import Decimal

from invoicekit.discounts import bulk_discount_rate


def test_tier_boundaries():
    assert bulk_discount_rate(100) == Decimal("0.10")
    assert bulk_discount_rate(101) == Decimal("0.10")
    assert bulk_discount_rate(99) == Decimal("0.05")
    assert bulk_discount_rate(50) == Decimal("0.05")
    assert bulk_discount_rate(49) == Decimal("0")
