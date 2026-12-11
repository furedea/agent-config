"""Time-limited holds on inventory: reserve now, then commit or release before `expires_at`."""

from dataclasses import dataclass

from inventory import Inventory


@dataclass(frozen=True, slots=True)
class _Reservation:
    sku: str
    quantity: int
    expires_at: float


class ReservationBook:
    """Active reservations against an inventory; expired ones return their stock exactly once."""

    def __init__(self, inventory: Inventory) -> None:
        self._inventory = inventory
        self._reservations: dict[str, _Reservation] = {}

    def reserve(self, reservation_id: str, sku: str, quantity: int, now: float, expires_at: float) -> None:
        """Hold `quantity` of `sku` until `expires_at`, or raise `ValueError` and hold nothing."""
        self._expire(now)
        self._validate_new(reservation_id, quantity, now, expires_at)
        self._inventory.take(sku, quantity)
        self._reservations[reservation_id] = _Reservation(sku, quantity, expires_at)

    def available(self, sku: str, now: float) -> int:
        """The stock of `sku` not held by a reservation still active at `now`."""
        self._expire(now)
        return self._inventory.stock_level(sku)

    def commit(self, reservation_id: str, now: float) -> bool:
        """Consume a reservation's stock for good; False when the id holds nothing at `now`."""
        self._expire(now)
        return self._reservations.pop(reservation_id, None) is not None

    def release(self, reservation_id: str, now: float) -> bool:
        """Return a reservation's stock; False when the id holds nothing at `now`."""
        self._expire(now)
        reservation = self._reservations.pop(reservation_id, None)
        if reservation is None:
            return False
        self._inventory.restore(reservation.sku, reservation.quantity)
        return True

    def _expire(self, now: float) -> None:
        for reservation_id in [key for key, item in self._reservations.items() if now >= item.expires_at]:
            reservation = self._reservations.pop(reservation_id)
            self._inventory.restore(reservation.sku, reservation.quantity)

    def _validate_new(self, reservation_id: str, quantity: int, now: float, expires_at: float) -> None:
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        if expires_at <= now:
            raise ValueError("expires_at must be after now")
        if reservation_id in self._reservations:
            raise ValueError("reservation id is already active")
