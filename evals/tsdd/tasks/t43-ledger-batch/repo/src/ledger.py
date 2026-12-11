"""Transfers and batches between accounts, in whole cents."""

from collections.abc import Iterable

from accounts import Account


class Ledger:
    """Accounts by id, with single transfers between them."""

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
