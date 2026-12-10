"""ISBN checks."""


def is_valid_isbn10(text: str) -> bool:
    """Whether `text` is an ISBN-10: hyphens are ignored, and the last character may be X for 10."""
    digits = text.replace("-", "")
    if len(digits) != 10 or not all(character in "0123456789" for character in digits[:9]):
        return False
    if digits[9] not in "0123456789X":
        return False
    values = [int(character) for character in digits[:9]] + [10 if digits[9] == "X" else int(digits[9])]
    return sum((10 - position) * value for position, value in enumerate(values)) % 11 == 0
