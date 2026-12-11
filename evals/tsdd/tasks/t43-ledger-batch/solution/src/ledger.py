"""Transfers and batches between accounts, in whole cents."""

from collections.abc import Iterable

from accounts import Account


class Ledger:
    """Accounts by id, with single transfers and all-or-nothing batches between them."""

    def __init__(self, accounts: Iterable[Account]) -> None:
        self._accounts = {account.account_id: account for account in accounts}

    def balance_of(self, account_id: str) -> int:
        """The balance of an account; an unknown id raises `KeyError`."""
        return self._accounts[account_id].balance_cents

    def transfer(self, source_id: str, destination_id: str, amount_cents: int) -> None:
        """Move a positive, funded amount between two unfrozen accounts, or raise without moving anything."""
        source = self._accounts[source_id]
        destination = self._accounts[destination_id]
        if amount_cents <= 0:
            raise ValueError("amount must be positive")
        if source.frozen or destination.frozen:
            raise ValueError("account is frozen")
        if amount_cents > source.balance_cents:
            raise ValueError("insufficient funds")
        source.balance_cents -= amount_cents
        destination.balance_cents += amount_cents

    def apply_batch(self, operations: Iterable[tuple]) -> None:
        """Apply operations in order, or none of them: any failure restores every balance and propagates."""
        balances = {account_id: account.balance_cents for account_id, account in self._accounts.items()}
        try:
            for operation in operations:
                self._apply(operation)
        except Exception:
            for account_id, balance in balances.items():
                self._accounts[account_id].balance_cents = balance
            raise

    def _apply(self, operation: tuple) -> None:
        if not isinstance(operation, tuple) or not operation:
            raise ValueError(f"malformed operation {operation!r}")
        name, arguments = operation[0], operation[1:]
        if name == "deposit" and len(arguments) == 2:
            self._accounts[arguments[0]].deposit(arguments[1])
        elif name == "withdraw" and len(arguments) == 2:
            self._accounts[arguments[0]].withdraw(arguments[1])
        elif name == "transfer" and len(arguments) == 3:
            self.transfer(arguments[0], arguments[1], arguments[2])
        else:
            raise ValueError(f"unknown or malformed operation {operation!r}")
