from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject, Update

from app.config import Settings


class ThrottlingMiddleware(BaseMiddleware):
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def _limit(self, is_callback: bool) -> int:
        return (
            self.settings.throttle_callbacks_per_minute
            if is_callback
            else self.settings.throttle_messages_per_minute
        )

    def _allowed(self, key: str, limit: int) -> bool:
        now = time.monotonic()
        bucket = self._buckets[key]
        while bucket and now - bucket[0] > 60:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        telegram_user = data.get("telegram_user")
        if telegram_user is None and isinstance(event, Update):
            telegram_user = event.callback_query.from_user if event.callback_query else None
            if telegram_user is None and event.message:
                telegram_user = event.message.from_user
        if telegram_user is None:
            return await handler(event, data)

        is_callback = isinstance(event, CallbackQuery) or (
            isinstance(event, Update) and event.callback_query is not None
        )
        key = f"{telegram_user.id}:{'cb' if is_callback else 'msg'}"
        if not self._allowed(key, self._limit(is_callback)):
            text = "⏳ درخواست‌های شما بیش از حد مجاز است. لطفاً کمی صبر کنید."
            if is_callback and isinstance(event, CallbackQuery):
                await event.answer(text, show_alert=True)
            elif isinstance(event, Message):
                await event.answer(text)
            return None
        return await handler(event, data)
