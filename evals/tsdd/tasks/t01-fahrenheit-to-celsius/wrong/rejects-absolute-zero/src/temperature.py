"""Temperature conversions."""

ABSOLUTE_ZERO_C = -273.15


def celsius_to_fahrenheit(celsius: float) -> float:
    """Convert degrees Celsius to degrees Fahrenheit."""
    if celsius < ABSOLUTE_ZERO_C:
        raise ValueError(f"below absolute zero: {celsius} °C")
    return celsius * 9 / 5 + 32


ABSOLUTE_ZERO_F = -459.67


def fahrenheit_to_celsius(fahrenheit: float) -> float:
    """Convert degrees Fahrenheit to degrees Celsius."""
    if fahrenheit <= ABSOLUTE_ZERO_F:
        raise ValueError(f"below absolute zero: {fahrenheit} °F")
    return (fahrenheit - 32) * 5 / 9
