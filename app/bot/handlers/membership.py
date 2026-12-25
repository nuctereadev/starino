from __future__ import annotations

from aiogram import F, Router
from aiogram.types import CallbackQuery

from app.bot.keyboards.common import main_reply_keyboard
from app.services.membership_service import MembershipService

router = Router(name="membership")


@router.callback_query(F.data == "membership:verify")
async def membership_verify(callback: CallbackQuery, session) -> None:
    service = MembershipService(callback.bot, session)
    user_id = callback.from_user.id
    service.invalidate(user_id)
    if await service.is_member(user_id, force=True):
        await callback.answer("✓ عضویت تأیید شد", show_alert=True)
        await callback.message.answer("به STARINO خوش آمدید.", reply_markup=main_reply_keyboard())
    else:
        await callback.answer("هنوز عضو گروه نیستید", show_alert=True)