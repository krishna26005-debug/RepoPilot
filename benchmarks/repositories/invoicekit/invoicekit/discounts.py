"""Bulk and promotional discounts."""

from decimal import Decimal

DISCOUNT_CODES = {
    "WELCOME10": Decimal("0.10"),
    "SPRING15": Decimal("0.15"),
    "VIP25": Decimal("0.25"),
}


class InvalidDiscountCode(ValueError):
    """Raised when an unknown promotional code is used."""


def bulk_discount_rate(quantity: int) -> Decimal:
    """Return the bulk discount rate for a line quantity.

    100 units or more get 10%, 50 units or more get 5%.
    """
    if quantity >= 100:
        return Decimal("0.10")
    if quantity >= 50:
        return Decimal("0.05")
    return Decimal("0")


def code_discount_rate(code) -> Decimal:
    """Return the discount rate for a promotional code (case-insensitive)."""
    if code is None:
        return Decimal("0")
    rate = DISCOUNT_CODES.get(code.strip().upper())
    if rate is None:
        raise InvalidDiscountCode(f"unknown discount code: {code}")
    return rate
