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
    """The base-36 representation of `value`, built digit by digit from the least significant."""
    if value < 0:
        raise ValueError(f"base 36 encodes non-negative integers, not {value}")
    encoded = []
    while value:
        value, remainder = divmod(value, 36)
        encoded.append(DIGITS[remainder])
    return "".join(reversed(encoded))
