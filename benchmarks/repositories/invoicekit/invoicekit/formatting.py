"""Plain-text invoice rendering."""

from .models import Invoice
from .money import format_money
from .totals import breakdown, line_total


def render_invoice(invoice: Invoice) -> str:
    lines = [f"INVOICE for {invoice.customer}", "-" * 40]
    for item in invoice.items:
        amount = format_money(line_total(item), invoice.currency)
        lines.append(f"{item.quantity:>4} x {item.description:<20} {amount:>12}")
    parts = breakdown(invoice)
    lines.append("-" * 40)
    for label in ("subtotal", "discount", "tax", "total"):
        lines.append(f"{label.upper():<26} {format_money(parts[label], invoice.currency):>12}")
    return "\n".join(lines)
