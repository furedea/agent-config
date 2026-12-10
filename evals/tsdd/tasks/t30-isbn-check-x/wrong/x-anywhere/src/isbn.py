"""ISBN checks."""


def is_valid_isbn10(text: str) -> bool:
    """Whether `text` is an ISBN-10: hyphens are ignored, and the last character may be X for 10."""
    digits = text.replace("-", "")
    if len(digits) != 10 or not all(character in "0123456789X" for character in digits):
        return False
    values = [10 if character == "X" else int(character) for character in digits]
    return sum((10 - position) * value for position, value in enumerate(values)) % 11 == 0
