"""Money helpers built on Decimal."""

from decimal import ROUND_HALF_UP, Decimal

CURRENCY_SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹"}


def to_decimal(value) -> Decimal:
    """Convert int/str/Decimal to Decimal. Floats are rejected to avoid binary rounding."""
    if isinstance(value, float):
        raise TypeError("use str or Decimal for money values, not float")
    return Decimal(value)


def round_money(amount: Decimal) -> Decimal:
    """Round to cents using commercial rounding (half up)."""
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def to_cents(amount: Decimal) -> int:
    """Return the integer number of cents for an amount."""
    return int(round_money(amount) * 100)


def format_money(amount: Decimal, currency: str = "USD") -> str:
    """Format an amount with a currency symbol and thousands separators."""
    symbol = CURRENCY_SYMBOLS.get(currency, currency + " ")
    rounded = round_money(amount)
    sign = "-" if rounded < 0 else ""
    return f"{sign}{symbol}{abs(rounded):,.2f}"
