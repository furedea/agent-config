import pytest

from accounts import Account
from ledger import Ledger


def make_ledger(*accounts):
    return Ledger(accounts)


def test_a_transfer_moves_money_between_accounts():
    ledger = make_ledger(Account("a", 100), Account("b", 10))

    ledger.transfer("a", "b", 30)

    assert (ledger.balance_of("a"), ledger.balance_of("b")) == (70, 40)


def test_a_transfer_to_the_same_account_leaves_the_balance_unchanged():
    ledger = make_ledger(Account("a", 100))

    ledger.transfer("a", "a", 40)

    assert ledger.balance_of("a") == 100


@pytest.mark.parametrize(
    ("source", "destination", "amount"),
    [("a", "b", 0), ("a", "b", -1), ("a", "b", 101)],
)
def test_an_invalid_transfer_is_rejected_and_moves_nothing(source, destination, amount):
    ledger = make_ledger(Account("a", 100), Account("b", 10))

    with pytest.raises(ValueError):
        ledger.transfer(source, destination, amount)

    assert (ledger.balance_of("a"), ledger.balance_of("b")) == (100, 10)


def test_a_transfer_involving_a_frozen_account_is_rejected_and_moves_nothing():
    ledger = make_ledger(Account("a", 100), Account("b", 10, frozen=True))

    with pytest.raises(ValueError):
        ledger.transfer("a", "b", 1)

    with pytest.raises(ValueError):
        ledger.transfer("b", "a", 1)

    assert (ledger.balance_of("a"), ledger.balance_of("b")) == (100, 10)


def test_an_unknown_account_raises_key_error():
    ledger = make_ledger(Account("a", 100))

    with pytest.raises(KeyError):
        ledger.balance_of("missing")

    with pytest.raises(KeyError):
        ledger.transfer("a", "missing", 1)
