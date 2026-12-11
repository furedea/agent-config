import pytest

from accounts import Account
from ledger import Ledger


def make_ledger():
    return Ledger([Account("a", 100), Account("b", 0), Account("c", 0)])


def balances(ledger):
    return ledger.balance_of("a"), ledger.balance_of("b"), ledger.balance_of("c")


def test_operations_apply_in_order_and_later_ones_see_earlier_ones():
    ledger = make_ledger()

    ledger.apply_batch([("deposit", "a", 50), ("transfer", "a", "b", 150), ("withdraw", "b", 150)])

    assert balances(ledger) == (0, 0, 0)


def test_a_batch_that_runs_out_of_funds_rolls_back_every_operation():
    ledger = make_ledger()

    with pytest.raises(ValueError):
        ledger.apply_batch([("transfer", "a", "b", 60), ("withdraw", "a", 60)])

    assert balances(ledger) == (100, 0, 0)


def test_two_transfers_cannot_spend_the_same_money_twice_in_one_batch():
    ledger = make_ledger()

    with pytest.raises(ValueError):
        ledger.apply_batch([("transfer", "a", "b", 60), ("transfer", "a", "c", 60)])

    assert balances(ledger) == (100, 0, 0)


def test_an_unknown_account_rolls_back_and_raises_key_error():
    ledger = make_ledger()

    with pytest.raises(KeyError):
        ledger.apply_batch([("deposit", "a", 10), ("transfer", "a", "missing", 5)])

    assert balances(ledger) == (100, 0, 0)


@pytest.mark.parametrize(
    "operation",
    [("frobnicate", "a", 1), ("deposit", "a"), ("transfer", "a", "b"), ("deposit", "a", 1, 2)],
)
def test_an_unknown_or_malformed_operation_rolls_back_and_raises_value_error(operation):
    ledger = make_ledger()

    with pytest.raises(ValueError):
        ledger.apply_batch([("deposit", "a", 10), operation])

    assert balances(ledger) == (100, 0, 0)


def test_a_frozen_account_later_in_the_batch_rolls_back_the_earlier_operations():
    ledger = Ledger([Account("a", 100), Account("b", 0), Account("c", 0, frozen=True)])

    with pytest.raises(ValueError):
        ledger.apply_batch([("deposit", "a", 10), ("transfer", "a", "c", 5)])

    assert (ledger.balance_of("a"), ledger.balance_of("b"), ledger.balance_of("c")) == (100, 0, 0)


def test_a_self_transfer_inside_a_batch_needs_the_funds_and_changes_nothing():
    ledger = make_ledger()

    ledger.apply_batch([("transfer", "a", "a", 100), ("withdraw", "a", 100)])

    assert balances(ledger) == (0, 0, 0)

    with pytest.raises(ValueError):
        ledger.apply_batch([("deposit", "b", 10), ("transfer", "b", "b", 50)])

    assert balances(ledger) == (0, 0, 0)


def test_an_empty_batch_changes_nothing():
    ledger = make_ledger()

    ledger.apply_batch([])

    assert balances(ledger) == (100, 0, 0)
