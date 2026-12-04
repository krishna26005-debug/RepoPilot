from decimal import Decimal

import pytest

from invoicekit.models import Invoice
from invoicekit.tax import tax_rate


def test_uk_rate():
    assert tax_rate("UK") == Decimal("0.20")


def test_other_regions_still_rejected():
    with pytest.raises(ValueError):
        Invoice("X", region="CA")
