"""Invoice data model."""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import List, Optional

from .money import to_decimal

SUPPORTED_REGIONS = ("US", "EU", "IN", "UK")


@dataclass
class LineItem:
    sku: str
    description: str
    unit_price: Decimal
    quantity: int = 1

    def __post_init__(self):
        self.unit_price = to_decimal(self.unit_price)
        if not self.sku:
            raise ValueError("sku is required")
        if self.quantity < 1:
            raise ValueError("quantity must be at least 1")
        if self.unit_price < 0:
            raise ValueError("unit_price cannot be negative")


@dataclass
class Invoice:
    customer: str
    items: List[LineItem] = field(default_factory=list)
    discount_code: Optional[str] = None
    region: str = "US"
    currency: str = "USD"

    def __post_init__(self):
        if self.region not in SUPPORTED_REGIONS:
            raise ValueError(f"unsupported region: {self.region}")

    def add_item(self, item: LineItem) -> None:
        self.items.append(item)
