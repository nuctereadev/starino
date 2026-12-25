from __future__ import annotations

from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.services.admin_service import AdminService
from app.services.order_service import OrderService
from app.services.payment_service import PaymentService
from app.services.referral_service import ReferralService
from app.services.settings_service import SettingsService
from app.services.support_service import SupportService
from app.services.trust_service import TrustService
from app.services.user_service import UserService
from app.services.wallet_service import WalletService
from app.utils.text import h


def settings() -> Settings:
    return get_settings()


async def get_db_user(session: AsyncSession, telegram_id: int):
    from app.repositories.user_repository import UserRepository

    return await UserRepository(session).get_by_telegram_id(telegram_id)


async def safe_edit(message, text: str, reply_markup=None) -> None:
    try:
        await message.edit_text(text, reply_markup=reply_markup, parse_mode="HTML")
    except Exception:
        await message.answer(text, reply_markup=reply_markup, parse_mode="HTML")


async def show_main_menu(message_or_callback, user=None) -> None:
    from app.bot.keyboards.common import main_reply_keyboard
    from app.services.settings_service import SettingsService

    session = getattr(message_or_callback, "_session", None)
    text = "🏠 منوی اصلی استارینو"
    if session is not None:
        try:
            text = await SettingsService(session).get("main_menu_text", text)
        except Exception:
            pass
    markup = main_reply_keyboard()
    if hasattr(message_or_callback, "answer"):
        await message_or_callback.answer(text, reply_markup=markup, parse_mode="HTML")
    else:
        await message_or_callback.message.answer(text, reply_markup=markup, parse_mode="HTML")


def services(session: AsyncSession, app_settings=None):
    app_settings = app_settings or get_settings()
    return {
        "settings": SettingsService(session),
        "users": UserService(session),
        "wallet": WalletService(session),
        "orders": OrderService(session),
        "payments": PaymentService(session, app_settings),
        "referrals": ReferralService(session),
        "support": SupportService(session),
        "trust": TrustService(session),
        "admin": AdminService(session, app_settings),
    }


async def require_registered(data: dict) -> tuple[object, object] | None:
    user = data.get("db_user")
    if user is None:
        await _reply_not_registered(data)
        return None
    return user, data["session"]


async def _reply_not_registered(data: dict) -> None:

    event = data.get("_event")
    text = "ابتدا با ارسال /start ثبت‌نام کنید."
    if isinstance(event, CallbackQuery):
        await event.answer(text, show_alert=True)
        if event.message:
            await event.message.answer(text)
    elif isinstance(event, Message):
        await event.answer(text)


def order_summary_text(order, product_name: str | None = None) -> str:
    return (
        f"🧾 <b>خلاصه سفارش</b>\n\n"
        f"شماره سفارش: <code>{order.order_number}</code>\n"
        f"کد پیگیری: <code>{order.tracking_code}</code>\n"
        f"محصول: {h(product_name or (order.items[0].product_name if order.items else '—'))}\n"
        f"تعداد: {order.items[0].quantity if order.items else '—'}\n"
        f"مبلغ کل: {order.total_amount:,} تومان\n"
        f"وضعیت پرداخت: {__import__('app.utils.enums', fromlist=['enum_value']).enum_value(order.payment_status)}\n"
        f"وضعیت تحویل: {__import__('app.utils.enums', fromlist=['enum_value']).enum_value(order.delivery_status)}\n"
    )
