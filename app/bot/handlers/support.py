from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot.callbacks import SupportCB
from app.bot.states import SupportStates
from app.bot.utils import services
from app.config import get_settings
from app.core.exceptions import StarinoError

router = Router(name="support")


@router.callback_query(SupportCB.filter(F.action == "new"))
async def support_new(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(SupportStates.subject)
    await callback.message.answer("🎫 موضوع تیکت را وارد کنید:")
    await callback.answer()


@router.message(SupportStates.subject)
async def support_subject(message: Message, state: FSMContext) -> None:
    await state.update_data(subject=message.text)
    await state.set_state(SupportStates.message)
    await message.answer("📝 پیام خود را بنویسید:")


@router.message(SupportStates.message)
async def support_message(message: Message, state: FSMContext, session) -> None:
    data = await state.get_data()
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(message.from_user.id)
    try:
        thread = await svc["support"].create_ticket(user.id, data.get("subject", "پشتیبانی"), message.text or "")
    except StarinoError as exc:
        await message.answer(exc.user_message)
        await state.clear()
        return
    await state.clear()
    await message.answer(f"✅ تیکت #{thread.ticket.ticket_number} ثبت شد.")


@router.callback_query(SupportCB.filter(F.action == "open"))
async def support_open(callback: CallbackQuery, callback_data: SupportCB, session) -> None:
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(callback.from_user.id)
    thread = await svc["support"].get_mine(callback_data.ticket_id, user.id)
    lines = [f"🎫 <b>تیکت {thread.ticket.ticket_number}</b>\nوضعیت: {thread.ticket.status.value}\n"]
    for msg in thread.messages:
        sender = "شما" if msg.sender_type.value == "user" else "پشتیبانی"
        lines.append(f"[{sender}] {msg.text}")
    await callback.message.edit_text("\n".join(lines), parse_mode="HTML")
    await callback.answer()


@router.callback_query(SupportCB.filter(F.action == "indirect"))
async def support_indirect(callback: CallbackQuery, session) -> None:
    svc = services(session, get_settings())
    url = await svc["settings"].get("support_indirect_url")
    if url:
        await callback.message.answer(f"لینک پشتیبانی غیرمستقیم: {url}")
    else:
        await callback.answer("تنظیم نشده است", show_alert=True)
    await callback.answer()


@router.callback_query(SupportCB.filter(F.action == "community"))
async def support_community(callback: CallbackQuery, session) -> None:
    svc = services(session, get_settings())
    url = await svc["settings"].get("support_community_url")
    if url:
        await callback.message.answer(f"گروه/انجمن: {url}")
    else:
        await callback.answer("تنظیم نشده است", show_alert=True)
    await callback.answer()
