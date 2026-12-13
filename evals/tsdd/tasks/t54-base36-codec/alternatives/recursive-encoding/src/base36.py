"""Non-negative integers in base 36."""

DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"


def decode_base36(text: str) -> int:
    """The value of a base-36 number; empty text or a digit outside base 36 raises `ValueError`."""
    if not text:
        raise ValueError("empty base-36 number")
    value = 0
    for character in text:
        if character not in DIGITS:
            raise ValueError(f"not a base-36 digit: {character!r}")
        value = value * 36 + DIGITS.index(character)
    return value


def encode_base36(value: int) -> str:
    """The base-36 representation of a non-negative integer, built most significant digit first."""
    if value < 0:
        raise ValueError(f"base 36 encodes non-negative integers, not {value}")
    if value < 36:
        return DIGITS[value]
    higher, remainder = divmod(value, 36)
    return encode_base36(higher) + DIGITS[remainder]
