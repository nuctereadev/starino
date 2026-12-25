from __future__ import annotations

from aiogram import Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from app.bot.states import TrackingStates
from app.bot.utils import services
from app.config import get_settings
from app.core.exceptions import StarinoError
from app.utils.validators import normalize_tracking_code

router = Router(name="tracking")


@router.message(TrackingStates.code)
async def tracking_code_text(message: Message, state: FSMContext, session) -> None:
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(message.from_user.id)
    try:
        code = normalize_tracking_code(message.text or "")
    except Exception as exc:
        await message.answer(str(getattr(exc, "user_message", "کد نامعتبر است.")))
        return
    try:
        order = await svc["orders"].track(user.id, code)
    except StarinoError as exc:
        await message.answer(exc.user_message)
        await state.clear()
        return
    await state.clear()
    item = order.items[0] if order.items else None
    from app.utils.enums import enum_value

    await message.answer(
        "━━━━━━━━━━━━━━━━━━━━\n"
        "TRACKING · STARINO\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"شماره سفارش: <code>{order.order_number}</code>\n"
        f"کد پیگیری: <code>{order.tracking_code}</code>\n\n"
        f"محصول: {item.product_name if item else '—'}\n"
        f"تعداد: {item.quantity if item else '—'}\n"
        f"مبلغ: {order.total_amount:,} تومان\n\n"
        f"پرداخت: {enum_value(order.payment_status)}\n"
        f"تحویل: {enum_value(order.delivery_status)}\n\n"
        f"ایجاد: {order.created_at.strftime('%Y-%m-%d %H:%M')}\n"
        f"بروزرسانی: {order.updated_at.strftime('%Y-%m-%d %H:%M')}",
        parse_mode="HTML",
    )
