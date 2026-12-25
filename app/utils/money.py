from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal

from app.core.exceptions import ValidationError

PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
MAX_TOMAN = 10**15


def parse_toman(value: str) -> int:
    """Parse a user-entered Toman amount without ever using float."""
    normalized = value.translate(PERSIAN_DIGITS).strip().replace(",", "").replace("٬", "")
    normalized = normalized.replace("تومان", "").strip()
    if not normalized or not normalized.isdigit():
        raise ValidationError(user_message="مبلغ باید یک عدد صحیح به تومان باشد.")
    amount = int(normalized)
    if amount <= 0:
        raise ValidationError(user_message="مبلغ باید بزرگ‌تر از صفر باشد.")
    if amount > MAX_TOMAN:
        raise ValidationError(user_message="مبلغ واردشده بیش از حد مجاز است.")
    return amount


def format_toman(amount: int, *, with_unit: bool = True) -> str:
    formatted = f"{int(amount):,}".replace(",", "٬")
    return f"{formatted} تومان" if with_unit else formatted


def format_asset(amount: Decimal | str, currency: str) -> str:
    value = Decimal(str(amount))
    text = format(value.normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return f"{text} {currency.upper()}"


def percent_of(amount: int, percent: Decimal, *, maximum: int | None = None) -> int:
    if amount <= 0:
        return 0
    raw = (Decimal(amount) * Decimal(percent) / Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    result = int(raw)
    if maximum is not None:
        result = min(result, maximum)
    return max(0, result)


def ceil_div(numerator: int, denominator: int) -> int:
    if denominator <= 0:
        raise ValueError("denominator must be positive")
    return -(-numerator // denominator)


_TON_ADDRESS = re.compile(r"^(?:EQ|UQ)[A-Za-z0-9_-]{46}$|^-?[0-9a-fA-F]{64}$")
_TRX_ADDRESS = re.compile(r"^T[1-9A-HJ-NP-Za-km-z]{33}$")


def is_ton_address(value: str) -> bool:
    return bool(_TON_ADDRESS.fullmatch(value))


def is_trx_address(value: str) -> bool:
    return bool(_TRX_ADDRESS.fullmatch(value))
