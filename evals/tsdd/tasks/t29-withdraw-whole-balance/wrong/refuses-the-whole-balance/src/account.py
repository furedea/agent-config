"""A bank account in whole cents."""


class InsufficientFunds(Exception):
    """Raised when a withdrawal exceeds the balance."""


class Account:
    """A balance in whole cents that never goes below zero."""

    def __init__(self, balance_cents: int = 0) -> None:
        if balance_cents < 0:
            raise ValueError("balance cannot be negative")
        self.balance_cents = balance_cents

    def deposit(self, amount_cents: int) -> None:
        """Add a positive amount."""
        if amount_cents <= 0:
            raise ValueError("amount must be positive")
        self.balance_cents += amount_cents

    def withdraw(self, amount_cents: int) -> None:
        """Take a positive amount out, or raise InsufficientFunds when it exceeds the balance."""
        if amount_cents <= 0:
            raise ValueError("amount must be positive")
        if amount_cents >= self.balance_cents:
            raise InsufficientFunds(f"{amount_cents} requested, {self.balance_cents} available")
        self.balance_cents -= amount_cents
