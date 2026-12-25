from __future__ import annotations

import html
import re
from datetime import datetime


def h(value: object | None) -> str:
    """Escape any dynamic value before putting it into an HTML message."""
    return html.escape(str(value if value is not None else ""), quote=False)


def display_name(first_name: str | None, last_name: str | None = None) -> str:
    return " ".join(part.strip() for part in (first_name, last_name) if part and part.strip()) or "کاربر"


def mask_identifier(value: str, *, visible: int = 4) -> str:
    if len(value) <= visible * 2:
        return value[:2] + "***"
    return f"{value[:visible]}…{value[-visible:]}"


def truncate(value: str, limit: int = 150) -> str:
    value = value.strip()
    return value if len(value) <= limit else value[: limit - 1] + "…"


def clean_text(value: str, *, min_length: int = 1, max_length: int = 2000) -> str:
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", value or "").strip()
    if len(value) < min_length:
        raise ValueError(f"text must have at least {min_length} characters")
    if len(value) > max_length:
        raise ValueError(f"text must have at most {max_length} characters")
    return value


def format_dt(value: datetime | None, *, with_time: bool = True) -> str:
    if value is None:
        return "—"
    # Stored and returned as UTC; display in a stable, unambiguous form.
    return value.strftime("%Y-%m-%d %H:%M UTC" if with_time else "%Y-%m-%d")


def to_persian_digits(value: object) -> str:
    translation = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
    return str(value).translate(translation)
