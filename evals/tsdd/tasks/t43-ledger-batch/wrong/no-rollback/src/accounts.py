"""One account's balance in whole cents."""


class Account:
    """A balance that only a positive deposit or a funded withdrawal may change, unless frozen."""

    def __init__(self, account_id: str, balance_cents: int = 0, frozen: bool = False) -> None:
        if balance_cents < 0:
            raise ValueError("balance must not be negative")
        self.account_id = account_id
        self.balance_cents = balance_cents
        self.frozen = frozen

    def deposit(self, amount_cents: int) -> None:
        """Add a positive amount; a frozen account accepts no money."""
        if amount_cents <= 0:
            raise ValueError("amount must be positive")
        if self.frozen:
            raise ValueError("account is frozen")
        self.balance_cents += amount_cents

    def withdraw(self, amount_cents: int) -> None:
        """Remove a positive amount the balance covers; a refusal leaves the balance unchanged."""
        if amount_cents <= 0:
            raise ValueError("amount must be positive")
        if self.frozen:
            raise ValueError("account is frozen")
        if amount_cents > self.balance_cents:
            raise ValueError("insufficient funds")
        self.balance_cents -= amount_cents
