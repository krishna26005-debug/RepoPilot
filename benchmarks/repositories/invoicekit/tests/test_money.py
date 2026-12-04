from decimal import Decimal

import pytest

from invoicekit.money import format_money, round_money, to_cents, to_decimal


def test_round_half_up():
    assert round_money(Decimal("2.345")) == Decimal("2.35")


def test_to_cents():
    assert to_cents(Decimal("12.34")) == 1234


def test_float_rejected():
    with pytest.raises(TypeError):
        to_decimal(1.5)


def test_format_money_thousands():
    assert format_money(Decimal("1234.5")) == "$1,234.50"


def test_format_negative():
    assert format_money(Decimal("-3"), "EUR") == "-€3.00"
