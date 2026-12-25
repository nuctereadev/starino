from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update

from app.services.admin_service import AdminService


class AdminMiddleware(BaseMiddleware):
    def __init__(self, settings) -> None:
        self.settings = settings

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        session = data["session"]
        telegram_user = data.get("telegram_user")
        if telegram_user is None:
            if isinstance(event, Update):
                telegram_user = event.callback_query.from_user if event.callback_query else None
                if telegram_user is None and event.message:
                    telegram_user = event.message.from_user
        if telegram_user is not None:
            service = AdminService(session, self.settings)
            data["admin_identity"] = await service.resolve(telegram_user.id)
        else:
            data["admin_identity"] = None
        return await handler(event, data)
