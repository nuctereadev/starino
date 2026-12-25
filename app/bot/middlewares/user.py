from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject, Update

from app.core.logging import user_id_var
from app.repositories.user_repository import UserRepository


class UserMiddleware(BaseMiddleware):
    def __init__(self, settings) -> None:
        self.settings = settings

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        session = data["session"]
        telegram_user = None
        if isinstance(event, Update):
            if event.message and event.message.from_user:
                telegram_user = event.message.from_user
            elif event.callback_query and event.callback_query.from_user:
                telegram_user = event.callback_query.from_user
        elif isinstance(event, Message) and event.from_user:
            telegram_user = event.from_user
        elif isinstance(event, CallbackQuery) and event.from_user:
            telegram_user = event.from_user

        if telegram_user is None:
            return await handler(event, data)

        user_id_var.set(str(telegram_user.id))
        user_repo = UserRepository(session)
        user = await user_repo.get_by_telegram_id(telegram_user.id)
        data["telegram_user"] = telegram_user
        data["db_user"] = user

        if user is not None and user.is_blocked:
            # Keep blocked users from using any feature, but allow /start to see the message.
            if isinstance(event, Message) and event.text and event.text.startswith("/start"):
                return await handler(event, data)
            text = "⛔ حساب کاربری شما محدود شده است. برای پیگیری با پشتیبانی تماس بگیرید."
            if isinstance(event, CallbackQuery):
                await event.answer(text, show_alert=True)
                return None
            if isinstance(event, Message):
                await event.answer(text)
                return None
            return None

        # Admin identity is resolved lazily in handlers/admin middleware if needed.
        return await handler(event, data)
