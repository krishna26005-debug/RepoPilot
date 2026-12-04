"""Invoice total calculation."""

from decimal import Decimal

from .discounts import bulk_discount_rate, code_discount_rate
from .models import Invoice, LineItem
from .money import round_money
from .tax import tax_for


def line_total(item: LineItem) -> Decimal:
    """Price of a line after its bulk discount."""
    gross = item.unit_price * item.quantity
    return gross * (Decimal("1") - bulk_discount_rate(item.quantity))


def subtotal(invoice: Invoice) -> Decimal:
    return sum((line_total(i) for i in invoice.items), Decimal("0"))


def invoice_total(invoice: Invoice) -> Decimal:
    """Subtotal minus code discount, plus tax on the discounted amount."""
    base = subtotal(invoice)
    discounted = base * (Decimal("1") - code_discount_rate(invoice.discount_code))
    tax = tax_for(discounted, invoice.region)
    return round_money(discounted + tax)


def breakdown(invoice: Invoice) -> dict:
    base = subtotal(invoice)
    rate = code_discount_rate(invoice.discount_code)
    discounted = base * (Decimal("1") - rate)
    tax = tax_for(discounted, invoice.region)
    return {
        "subtotal": round_money(base),
        "discount": round_money(base - discounted),
        "tax": round_money(tax),
        "total": round_money(discounted + tax),
    }
