from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    TelegramObject,
    Update,
)

from app.services.membership_service import MembershipService

logger = logging.getLogger(__name__)


def _mask_user_id(user_id: int) -> str:
    return f"***{str(user_id)[-4:]}"


def _allowed(event: TelegramObject, data: dict[str, Any]) -> bool:
    if data.get("admin_identity") is not None:
        return True
    if isinstance(event, Message):
        text = event.text or ""
        return text.startswith("/support")
    if isinstance(event, CallbackQuery):
        callback_data = event.data or ""
        return callback_data.startswith("membership:") or callback_data.startswith("sup:")
    if isinstance(event, Update):
        if event.message:
            text = event.message.text or ""
            if text.startswith("/support"):
                return True
        if event.callback_query:
            callback_data = event.callback_query.data or ""
            return callback_data.startswith("membership:") or callback_data.startswith("sup:")
    return False


class MembershipMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        session = data.get("session")
        bot = data.get("bot")
        telegram_user = data.get("telegram_user")

        # The bot is private-only. Never send membership or menu messages into groups.
        chat = None
        if isinstance(event, Update):
            if event.message is not None:
                chat = event.message.chat
            elif event.callback_query is not None and event.callback_query.message is not None:
                chat = event.callback_query.message.chat
        elif isinstance(event, Message):
            chat = event.chat
        elif isinstance(event, CallbackQuery) and event.message is not None:
            chat = event.message.chat
        if chat is not None and getattr(chat, "type", None) != "private":
            return None
        if telegram_user is None:
            if isinstance(event, Update):
                telegram_user = event.callback_query.from_user if event.callback_query else None
                if telegram_user is None and event.message:
                    telegram_user = event.message.from_user
            elif isinstance(event, Message):
                telegram_user = event.from_user
            elif isinstance(event, CallbackQuery):
                telegram_user = event.from_user

        if telegram_user is None:
            logger.debug("MembershipMiddleware: no telegram user, allow")
            return await handler(event, data)

        if bot is None:
            logger.warning("MembershipMiddleware: bot is None, allow user=%s", _mask_user_id(telegram_user.id))
            return await handler(event, data)

        service = MembershipService(bot, session)
        enabled = await service.is_enabled()
        group_id = await service.group_id()

        logger.info(
            "MembershipMiddleware: user=%s enabled=%s group_id=%s allowed_path=%s",
            _mask_user_id(telegram_user.id),
            enabled,
            group_id,
            _allowed(event, data),
        )

        if not enabled or group_id is None:
            logger.info("MembershipMiddleware: disabled or no group, allow user=%s", _mask_user_id(telegram_user.id))
            return await handler(event, data)

        if _allowed(event, data):
            logger.info("MembershipMiddleware: allowed path user=%s", _mask_user_id(telegram_user.id))
            return await handler(event, data)

        try:
            is_member = await service.is_member(telegram_user.id)
        except Exception as exc:
            logger.exception("MembershipMiddleware: membership check failed user=%s: %s", _mask_user_id(telegram_user.id), exc)
            is_member = False

        logger.info("MembershipMiddleware: user=%s is_member=%s", _mask_user_id(telegram_user.id), is_member)

        if is_member:
            return await handler(event, data)

        invite_url = await service.invite_url()
        buttons = []
        if invite_url:
            buttons.append([InlineKeyboardButton(text="عضویت در گروه", url=invite_url)])
        buttons.append([InlineKeyboardButton(text="✓ بررسی عضویت", callback_data="membership:verify")])
        text = (
            "برای استفاده از STARINO، ابتدا در گروه رسمی ما عضو شوید.\n"
            "پس از عضویت، روی «بررسی عضویت» بزنید."
        )

        try:
            if isinstance(event, Update):
                if event.callback_query is not None:
                    await event.callback_query.answer("ابتدا عضو گروه شوید", show_alert=True)
                    if event.callback_query.message is not None:
                        await event.callback_query.message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
                elif event.message is not None:
                    await event.message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
            elif isinstance(event, CallbackQuery):
                await event.answer("ابتدا عضو گروه شوید", show_alert=True)
                if event.message is not None:
                    await event.message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
            elif isinstance(event, Message):
                await event.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
        except Exception as exc:
            logger.exception("MembershipMiddleware: failed to send join message user=%s: %s", _mask_user_id(telegram_user.id), exc)

        return None