"""Pagination arithmetic."""


def page_count(total_items: int, page_size: int) -> int:
    """The number of pages needed to show `total_items` items, `page_size` per page."""
    if page_size <= 0:
        raise ValueError("page_size must be positive")
    return max(1, -(-total_items // page_size))
