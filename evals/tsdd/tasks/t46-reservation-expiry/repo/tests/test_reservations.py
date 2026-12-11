import pytest

from inventory import Inventory
from reservations import ReservationBook


def make_book(stock=None):
    inventory = Inventory({"widget": 10} if stock is None else stock)
    return ReservationBook(inventory), inventory


def test_a_reservation_holds_stock_out_of_available():
    book, inventory = make_book()
    book.reserve("r1", "widget", 4, now=0, expires_at=10)

    assert book.available("widget", now=1) == 6
    assert inventory.stock_level("widget") == 6


def test_releasing_a_reservation_returns_its_stock_exactly_once():
    book, _inventory = make_book()
    book.reserve("r1", "widget", 4, now=0, expires_at=10)

    assert book.release("r1", now=1) is True
    assert book.release("r1", now=1) is False
    assert book.available("widget", now=1) == 10


def test_committing_a_reservation_consumes_its_stock_for_good():
    book, _inventory = make_book()
    book.reserve("r1", "widget", 4, now=0, expires_at=10)

    assert book.commit("r1", now=1) is True
    assert book.release("r1", now=1) is False
    assert book.available("widget", now=1) == 6


def test_committing_or_releasing_an_unknown_id_returns_false():
    book, _inventory = make_book()

    assert book.commit("missing", now=0) is False
    assert book.release("missing", now=0) is False


@pytest.mark.parametrize(
    ("reservation_id", "quantity", "now", "expires_at"),
    [("r1", 0, 0, 10), ("r1", -1, 0, 10), ("r1", 1, 10, 10), ("r1", 11, 0, 10)],
)
def test_an_invalid_reservation_holds_nothing(reservation_id, quantity, now, expires_at):
    book, _inventory = make_book()

    with pytest.raises(ValueError):
        book.reserve(reservation_id, "widget", quantity, now=now, expires_at=expires_at)

    assert book.available("widget", now=0) == 10


def test_a_duplicate_active_id_is_rejected():
    book, _inventory = make_book()
    book.reserve("r1", "widget", 1, now=0, expires_at=10)

    with pytest.raises(ValueError):
        book.reserve("r1", "widget", 1, now=1, expires_at=10)
