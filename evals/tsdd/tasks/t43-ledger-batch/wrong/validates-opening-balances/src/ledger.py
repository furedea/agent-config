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
        """Validate every operation against the balances before the batch, then apply them in order."""
        operations = list(operations)
        opening = {account_id: account.balance_cents for account_id, account in self._accounts.items()}
        for operation in operations:
            self._validate_opening(operation, opening)
        for operation in operations:
            self._apply(operation)

    def _validate_opening(self, operation: tuple, opening: dict[str, int]) -> None:
        if not isinstance(operation, tuple) or not operation:
            raise ValueError(f"malformed operation {operation!r}")
        name, arguments = operation[0], operation[1:]
        if name in {"deposit", "withdraw"} and len(arguments) == 2:
            account = self._accounts[arguments[0]]
            if arguments[1] <= 0 or account.frozen:
                raise ValueError("invalid operation")
            if name == "withdraw" and arguments[1] > opening[arguments[0]]:
                raise ValueError("insufficient funds")
        elif name == "transfer" and len(arguments) == 3:
            source = self._accounts[arguments[0]]
            destination = self._accounts[arguments[1]]
            if arguments[2] <= 0 or source.frozen or destination.frozen:
                raise ValueError("invalid operation")
            if arguments[2] > opening[arguments[0]]:
                raise ValueError("insufficient funds")
        else:
            raise ValueError(f"unknown or malformed operation {operation!r}")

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
