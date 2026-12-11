from inventory import Inventory
from reservations import ReservationBook


def make_book(quantity=10):
    return ReservationBook(Inventory({"widget": quantity}))


def test_stock_returns_at_the_expiry_instant_and_only_once():
    book = make_book()
    book.reserve("r1", "widget", 4, now=0, expires_at=10)

    assert book.available("widget", now=9) == 6
    assert book.available("widget", now=10) == 10
    assert book.available("widget", now=25) == 10


def test_expired_stock_can_be_reserved_again():
    book = make_book(5)
    book.reserve("r1", "widget", 5, now=0, expires_at=10)

    book.reserve("r2", "widget", 5, now=10, expires_at=20)

    assert book.available("widget", now=10) == 0


def test_committing_at_the_expiry_instant_fails_and_returns_the_stock():
    book = make_book()
    book.reserve("r1", "widget", 4, now=0, expires_at=10)

    assert book.commit("r1", now=10) is False
    assert book.available("widget", now=10) == 10


def test_committing_just_before_expiry_consumes_the_stock_past_it():
    book = make_book()
    book.reserve("r1", "widget", 4, now=0, expires_at=10)

    assert book.commit("r1", now=9) is True
    assert book.available("widget", now=100) == 6


def test_releasing_an_expired_reservation_returns_false_and_restores_once():
    book = make_book()
    book.reserve("r1", "widget", 4, now=0, expires_at=10)

    assert book.release("r1", now=10) is False
    assert book.available("widget", now=10) == 10
    assert book.release("r1", now=11) is False
    assert book.available("widget", now=11) == 10


def test_an_expired_id_may_be_reused():
    book = make_book()
    book.reserve("r1", "widget", 3, now=0, expires_at=5)

    book.reserve("r1", "widget", 2, now=5, expires_at=20)

    assert book.available("widget", now=5) == 8


def test_only_the_reservations_expired_by_now_are_released():
    book = make_book()
    book.reserve("early", "widget", 4, now=0, expires_at=5)
    book.reserve("late", "widget", 3, now=0, expires_at=20)

    assert book.available("widget", now=10) == 7
    assert book.commit("late", now=10) is True
    assert book.available("widget", now=10) == 7
