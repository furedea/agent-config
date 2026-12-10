import pytest

from account import Account, InsufficientFunds


def test_the_whole_balance_can_be_withdrawn():
    account = Account(500)
    account.withdraw(500)
    assert account.balance_cents == 0


@pytest.mark.parametrize("amount", [501, 10_000])
def test_a_larger_withdrawal_is_refused_and_changes_nothing(amount):
    account = Account(500)
    with pytest.raises(InsufficientFunds):
        account.withdraw(amount)
    assert account.balance_cents == 500
