"""Stock levels per SKU."""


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
