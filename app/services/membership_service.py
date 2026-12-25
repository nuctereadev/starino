from __future__ import annotations

import time
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

from app.config import get_settings
from app.services.settings_service import SettingsService

# Shared across service instances so membership checks are effective across requests.
_MEMBERSHIP_CACHE: dict[int, tuple[bool, float]] = {}


class MembershipService:
    def __init__(self, bot: Bot, session: Any = None) -> None:
        self.bot = bot
        self.session = session

    def _cache_get(self, user_id: int, now: float, ttl: int) -> bool | None:
        cached = _MEMBERSHIP_CACHE.get(user_id)
        if cached is None:
            return None
        result, expires_at = cached
        if now > expires_at:
            _MEMBERSHIP_CACHE.pop(user_id, None)
            return None
        return result

    def _cache_set(self, user_id: int, result: bool, ttl: int) -> None:
        _MEMBERSHIP_CACHE[user_id] = (result, __import__("time").monotonic() + ttl)

    async def _setting(self, key: str, env_attr: str = "") -> str:
        if self.session is not None:
            try:
                from app.services.settings_service import SettingsService

                value = await SettingsService(self.session).get(key, "")
                if value:
                    return value
            except Exception:
                pass
        if env_attr:
            return str(getattr(get_settings(), env_attr, "") or "")
        return ""

    async def is_enabled(self) -> bool:
        db_value = await self._setting("membership_check_enabled", "")
        if db_value:
            return db_value.strip().lower() in {"1", "true", "yes", "on"}
        return bool(getattr(get_settings(), "membership_check_enabled", False))

    async def group_id(self) -> int | None:
        raw = await self._setting("required_group_id", "required_group_id")
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None

    async def invite_url(self) -> str:
        url = await self._setting("required_group_invite_url", "required_group_invite_url")
        if url:
            return url
        username = await self._setting("required_group_username", "required_group_username")
        if username:
            username = username.lstrip("@")
            return f"https://t.me/{username}"
        return ""

    async def is_member(self, user_id: int, *, force: bool = False) -> bool:
        if not await self.is_enabled():
            return True
        group_id = await self.group_id()
        if group_id is None:
            return True
        ttl = 120
        try:
            if self.session is not None:
                ttl = await SettingsService(self.session).get_int("membership_cache_ttl", 120)
        except Exception:
            pass
        now = time.monotonic()
        if not force:
            cached_result = self._cache_get(user_id, now, ttl)
            if cached_result is not None:
                return cached_result
        try:
            member = await self.bot.get_chat_member(group_id, user_id)
        except (TelegramBadRequest, TelegramForbiddenError):
            # Fail closed but allow retry; cache negative for a short time.
            self._cache_set(user_id, False, ttl)
            return False
        except Exception:
            self._cache_set(user_id, False, ttl)
            return False

        status = getattr(member, "status", None)
        if status in {"member", "administrator", "creator"}:
            result = True
        elif status == "restricted":
            result = bool(getattr(member, "is_member", True))
        else:
            result = False
        self._cache_set(user_id, result, ttl)
        return result

    def invalidate(self, user_id: int) -> None:
        _MEMBERSHIP_CACHE.pop(user_id, None)