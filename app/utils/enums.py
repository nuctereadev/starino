from __future__ import annotations


def enum_value(value) -> str:
    """Return an enum's value, or the original value if it is already a string."""
    return value.value if hasattr(value, "value") else str(value)
