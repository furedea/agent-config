from account import Account


def test_deposit_and_partial_withdrawal():
    account = Account(500)
    account.deposit(250)
    account.withdraw(100)
    assert account.balance_cents == 650
