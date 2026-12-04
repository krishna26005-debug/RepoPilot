"""Regional sales tax / VAT rates."""

from decimal import Decimal

TAX_RATES = {
    "US": Decimal("0.07"),
    "EU": Decimal("0.20"),
    "IN": Decimal("0.18"),
    "UK": Decimal("0.20"),
}


class UnknownRegion(KeyError):
    """Raised when no tax rate is configured for a region."""


def tax_rate(region: str) -> Decimal:
    try:
        return TAX_RATES[region]
    except KeyError:
        raise UnknownRegion(region) from None


def tax_for(amount: Decimal, region: str) -> Decimal:
    """Tax owed on a (post-discount) amount."""
    return amount * tax_rate(region)
