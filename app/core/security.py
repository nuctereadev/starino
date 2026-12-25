from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.config import Settings
from app.core.enums import AdminRole
from app.core.exceptions import ConfigurationError


def _fernet(settings: Settings) -> Fernet:
    digest = hashlib.sha256(settings.secret_key.get_secret_value().encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_json(data: dict[str, Any], settings: Settings) -> str:
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return _fernet(settings).encrypt(raw).decode("ascii")


def decrypt_json(token: str, settings: Settings) -> dict[str, Any]:
    if not token:
        return {}
    try:
        raw = _fernet(settings).decrypt(token.encode("ascii"))
    except (InvalidToken, ValueError) as exc:
        raise ConfigurationError("Unable to decrypt supplier credentials; check SECRET_KEY.") from exc
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ConfigurationError("Encrypted configuration is not an object.")
    return data


def generate_referral_code() -> str:
    return secrets.token_urlsafe(9).replace("-", "").replace("_", "")[:12].upper()


def generate_order_number() -> str:
    return f"ST-{secrets.token_hex(5).upper()}"


def generate_tracking_code() -> str:
    return secrets.token_hex(6).upper()


def generate_discount_code(prefix: str = "STARINO") -> str:
    return f"{prefix}-{secrets.token_hex(4).upper()}"


def constant_time_equals(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


def role_has_permission(role: AdminRole, permission: str) -> bool:
    if role == AdminRole.SUPERADMIN:
        return True
    if role == AdminRole.ADMIN:
        return permission not in {"settings.manage", "admins.manage"}
    if role == AdminRole.SUPPORT:
        return permission in {
            "dashboard.view",
            "orders.view",
            "orders.view_financial",
            "support.manage",
            "users.view",
            "reviews.manage",
        }
    return False
