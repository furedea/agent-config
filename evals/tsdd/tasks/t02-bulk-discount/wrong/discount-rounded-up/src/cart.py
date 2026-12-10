"""A shopping cart priced in whole cents."""


class Cart:
    """Lines of (unit price in cents, quantity)."""

    def __init__(self) -> None:
        self._lines: list[tuple[int, int]] = []

    def add(self, unit_price_cents: int, quantity: int) -> None:
        """Add a line; the quantity must be positive."""
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        self._lines.append((unit_price_cents, quantity))

    def subtotal_cents(self) -> int:
        """The sum of price times quantity over all lines."""
        return sum(price * quantity for price, quantity in self._lines)

    def total_cents(self) -> int:
        """The subtotal, less 10% (rounded down) from 10,000 cents on."""
        subtotal = self.subtotal_cents()
        discount = -(-subtotal // 10) if subtotal >= 10_000 else 0
        return subtotal - discount
