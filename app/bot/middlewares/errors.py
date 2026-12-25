from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware, Bot
from aiogram.types import CallbackQuery, Message, TelegramObject, Update

from app.core.exceptions import StarinoError

logger = logging.getLogger(__name__)


class ErrorMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        session = data.get("session")
        bot: Bot | None = data.get("bot")
        try:
            return await handler(event, data)
        except StarinoError as exc:
            if session is not None:
                try:
                    await session.rollback()
                except Exception:
                    pass
            await self._notify(event, bot, exc.user_message)
            return None
        except Exception as exc:
            if session is not None:
                try:
                    await session.rollback()
                except Exception:
                    pass
            logger.exception("Unhandled bot error: %s", exc)
            await self._notify(event, bot, "خطای داخلی رخ داد. لطفاً دوباره تلاش کنید.")
            return None

    async def _notify(self, event: TelegramObject, bot: Bot | None, text: str) -> None:
        try:
            if isinstance(event, CallbackQuery):
                await event.answer(text, show_alert=True)
                if event.message is not None:
                    await event.message.answer(text)
                return
            if isinstance(event, Message):
                await event.answer(text)
                return
            if isinstance(event, Update):
                if event.callback_query is not None:
                    await event.callback_query.answer(text, show_alert=True)
                    if event.callback_query.message is not None:
                        await event.callback_query.message.answer(text)
                elif event.message is not None:
                    await event.message.answer(text)
        except Exception:
            logger.debug("Failed to notify user about bot error")
