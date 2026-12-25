from __future__ import annotations

import re
from urllib.parse import urlparse

from app.core.exceptions import ValidationError
from app.utils.money import is_ton_address, is_trx_address

USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{4,31}$")
TRACKING_RE = re.compile(r"^[A-Z0-9]{8,32}$")
PHONE_RE = re.compile(r"^\+?[0-9]{8,15}$")


def normalize_telegram_username(value: str) -> str:
    normalized = (value or "").strip().lstrip("@")
    if normalized.startswith("https://t.me/") or normalized.startswith("t.me/"):
        normalized = normalized.split("t.me/", 1)[1].split("?", 1)[0].strip("/")
    if not USERNAME_RE.fullmatch(normalized):
        raise ValidationError(user_message="نام کاربری تلگرام معتبر نیست. نمونه: @username")
    return normalized


def normalize_telegram_link(value: str) -> str:
    value = (value or "").strip()
    if value.startswith("@"):
        username = normalize_telegram_username(value)
        return f"https://t.me/{username}"
    if value.startswith("t.me/"):
        value = "https://" + value
    parsed = urlparse(value)
    if parsed.scheme not in {"https", "http"} or parsed.netloc not in {"t.me", "telegram.me"}:
        raise ValidationError(user_message="لینک تلگرام معتبر نیست. نمونه: https://t.me/channel")
    path = parsed.path.strip("/")
    if not path or len(path) > 128:
        raise ValidationError(user_message="لینک تلگرام معتبر نیست.")
    return f"https://t.me/{path}"


def normalize_destination(kind: str, value: str) -> str:
    value = (value or "").strip()
    if not value:
        raise ValidationError(user_message="مقصد سفارش را وارد کنید.")
    if len(value) > 512:
        raise ValidationError(user_message="مقدار واردشده بیش از حد مجاز است.")
    if kind == "telegram_username":
        return normalize_telegram_username(value)
    if kind == "telegram_link":
        return normalize_telegram_link(value)
    if kind == "ton_address":
        if not is_ton_address(value):
            raise ValidationError(user_message="آدرس کیف پول TON معتبر نیست.")
        return value
    if kind == "trx_address":
        if not is_trx_address(value):
            raise ValidationError(user_message="آدرس کیف پول TRX معتبر نیست.")
        return value
    if kind == "custom_text":
        if len(value) < 2:
            raise ValidationError(user_message="مقدار واردشده کوتاه است.")
        return value
    raise ValidationError(user_message="نوع مقصد پشتیبانی نمی‌شود.")


def normalize_tracking_code(value: str) -> str:
    value = (value or "").strip().upper().replace(" ", "")
    if not TRACKING_RE.fullmatch(value):
        raise ValidationError(user_message="کد پیگیری معتبر نیست.")
    return value


def normalize_phone(value: str) -> str:
    normalized = (value or "").strip().replace(" ", "").replace("-", "")
    normalized = normalized.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
    if not normalized.startswith("+"):
        if normalized.startswith("00"):
            normalized = "+" + normalized[2:]
        elif normalized.startswith("0"):
            normalized = "+98" + normalized[1:]
        else:
            normalized = "+" + normalized
    if not PHONE_RE.fullmatch(normalized):
        raise ValidationError(user_message="شماره تلفن معتبر نیست.")
    return normalized


def validate_discount_code(value: str) -> str:
    value = (value or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9_-]{3,32}", value):
        raise ValidationError(user_message="کد تخفیف معتبر نیست.")
    return value


def validate_supplier_code(value: str) -> str:
    value = (value or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9_-]{2,40}", value):
        raise ValidationError(user_message="شناسه تأمین‌کننده باید شامل حروف انگلیسی کوچک، عدد، - یا _ باشد.")
    return value
