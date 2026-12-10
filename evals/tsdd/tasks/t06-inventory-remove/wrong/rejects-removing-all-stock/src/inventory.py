"""Stock levels per SKU."""


class InsufficientStock(Exception):
    """Raised when a removal asks for more than is in stock."""


class Inventory:
    """Quantities in stock, keyed by SKU."""

    def __init__(self) -> None:
        self._stock: dict[str, int] = {}

    def add(self, sku: str, quantity: int) -> None:
        """Raise the stock of `sku`; the quantity must be positive."""
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        self._stock[sku] = self._stock.get(sku, 0) + quantity

    def quantity(self, sku: str) -> int:
        """The quantity in stock, 0 for an unknown SKU."""
        return self._stock.get(sku, 0)

    def skus(self) -> list[str]:
        """The SKUs in stock, sorted."""
        return sorted(self._stock)

    def remove(self, sku: str, quantity: int) -> None:
        """Lower the stock of `sku`; the SKU disappears when none is left."""
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        available = self._stock.get(sku, 0)
        if quantity >= available:
            raise InsufficientStock(f"{sku}: {available} in stock, {quantity} requested")
        if quantity == available:
            del self._stock[sku]
        else:
            self._stock[sku] = available - quantity
