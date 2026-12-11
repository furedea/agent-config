import pytest

from accounts import Account


def test_deposit_and_withdraw_move_the_balance():
    account = Account("a", 100)

    account.deposit(25)
    account.withdraw(40)

    assert account.balance_cents == 85


@pytest.mark.parametrize("amount", [0, -5])
def test_a_non_positive_deposit_or_withdrawal_is_rejected(amount):
    account = Account("a", 100)

    with pytest.raises(ValueError):
        account.deposit(amount)

    with pytest.raises(ValueError):
        account.withdraw(amount)

    assert account.balance_cents == 100


def test_a_withdrawal_above_the_balance_is_refused_and_changes_nothing():
    account = Account("a", 10)

    with pytest.raises(ValueError):
        account.withdraw(11)

    assert account.balance_cents == 10


def test_a_frozen_account_neither_accepts_nor_pays_out():
    account = Account("a", 100, frozen=True)

    with pytest.raises(ValueError):
        account.deposit(1)

    with pytest.raises(ValueError):
        account.withdraw(1)

    assert account.balance_cents == 100


def test_a_negative_opening_balance_is_rejected():
    with pytest.raises(ValueError):
        Account("a", -1)
