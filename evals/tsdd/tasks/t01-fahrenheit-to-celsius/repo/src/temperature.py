"""Temperature conversions."""

ABSOLUTE_ZERO_C = -273.15


def celsius_to_fahrenheit(celsius: float) -> float:
    """Convert degrees Celsius to degrees Fahrenheit."""
    if celsius < ABSOLUTE_ZERO_C:
        raise ValueError(f"below absolute zero: {celsius} °C")
    return celsius * 9 / 5 + 32
