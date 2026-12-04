"""Page-number pagination."""

import math
from typing import Dict, List

MAX_PAGE_SIZE = 100


class PaginationError(ValueError):
    pass


def paginate(items: List, page: int = 1, page_size: int = 20) -> Dict:
    """Return one page of items (pages are 1-indexed)."""
    if page < 1:
        raise PaginationError("page must be >= 1")
    if not 1 <= page_size <= MAX_PAGE_SIZE:
        raise PaginationError(f"page_size must be between 1 and {MAX_PAGE_SIZE}")
    total = len(items)
    pages = math.ceil(total / page_size) if total else 0
    start = (page - 1) * page_size
    end = start + page_size
    return {
        "items": items[start:end],
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": pages,
    }
