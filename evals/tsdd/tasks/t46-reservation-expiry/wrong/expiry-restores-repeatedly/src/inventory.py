"""Stock on hand per SKU, after the reservations taken from it."""

from collections.abc import Mapping


class Inventory:
    """Quantities in stock, keyed by SKU; a reservation takes from here and a release returns here."""

    def __init__(self, stock: Mapping[str, int]) -> None:
        if any(quantity < 0 for quantity in stock.values()):
            raise ValueError("stock must not be negative")
        self._stock = dict(stock)

    def stock_level(self, sku: str) -> int:
        """The quantity in stock for `sku`, 0 for an unknown SKU."""
        return self._stock.get(sku, 0)

    def take(self, sku: str, quantity: int) -> None:
        """Remove `quantity` from stock, or raise `ValueError` and remove nothing."""
        if quantity > self.stock_level(sku):
            raise ValueError("insufficient stock")
        self._stock[sku] = self.stock_level(sku) - quantity

    def restore(self, sku: str, quantity: int) -> None:
        """Return `quantity` to stock for `sku`."""
        self._stock[sku] = self.stock_level(sku) + quantity
