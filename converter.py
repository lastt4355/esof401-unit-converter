"""Small, deterministic conversion rules, independent of HTTP and monitoring."""

import math
import re

# Each scale converts one unit to the group's base (metres or grams).
LENGTH = {
    "mm": 0.001,
    "cm": 0.01,
    "m": 1,
    "km": 1000,
    "in": 0.0254,
    "ft": 0.3048,
    "yd": 0.9144,
    "mi": 1609.344,
}
MASS = {"g": 1, "kg": 1000, "oz": 28.349523125, "lb": 453.59237}
ABSOLUTE_ZERO = {"c": -273.15, "f": -459.67, "k": 0.0}
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


class InvalidConversion(ValueError):
    """A validation error safe to return to the client."""


def convert(raw: str, source: str, target: str) -> float:
    if len(raw) > 64 or not NUMBER.fullmatch(raw):
        raise InvalidConversion("value must be a decimal number of at most 64 characters.")
    value = float(raw)
    if not math.isfinite(value) or abs(value) > 1e12:
        raise InvalidConversion("The absolute value must not exceed 1e12.")
    if value == 0 and any(c in "123456789" for c in raw.lower().split("e")[0]):
        raise InvalidConversion("value is too small to represent.")

    if source in ABSOLUTE_ZERO and target in ABSOLUTE_ZERO:
        if value < ABSOLUTE_ZERO[source]:
            raise InvalidConversion("Temperature is below absolute zero.")
        if source == target:
            return value
        if value == ABSOLUTE_ZERO[source]:
            return ABSOLUTE_ZERO[target]
        celsius = {"c": value, "f": (value - 32) * 5 / 9, "k": value - 273.15}[source]
        result = {"c": celsius, "f": celsius * 9 / 5 + 32, "k": celsius + 273.15}[target]
    else:
        for scale in (LENGTH, MASS):
            if source in scale and target in scale:
                result = value * (scale[source] / scale[target])
                if value != 0 and result == 0:
                    raise InvalidConversion("Result is too small to represent.")
                break
        else:
            raise InvalidConversion("Choose supported units from the same group.")

    # Hide floating-point noise while preserving small non-zero measurements.
    return float(f"{result:.12g}")
