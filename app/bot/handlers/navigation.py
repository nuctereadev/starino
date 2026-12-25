from __future__ import annotations

from aiogram import Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from app.bot.callbacks import NavCB
from app.bot.keyboards.common import main_reply_keyboard
from app.bot.utils import show_main_menu

router = Router(name="navigation")


@router.callback_query(NavCB.filter())
async def nav(callback: CallbackQuery, callback_data: NavCB, state: FSMContext, session) -> None:
    await state.clear()
    await callback.answer()
    to = callback_data.to
    if to == "main":
        await show_main_menu(callback)
        return
    if to == "shop":
        from app.bot.keyboards.shop import categories_keyboard
        from app.repositories.catalog_repository import CatalogRepository

        cats = await CatalogRepository(session).categories(active_only=True)
        await callback.message.answer(
            "🛍 <b>خرید محصول</b>", reply_markup=categories_keyboard(cats), parse_mode="HTML"
        )
        return
    if to == "wallet":
        from app.bot.keyboards.wallet import wallet_keyboard
        from app.bot.utils import services

        svc = services(session, __import__("app.config", fromlist=["get_settings"]).get_settings())
        user = await svc["users"].get_by_telegram_id(callback.from_user.id)
        wallet = await svc["wallet"].get(user.id) if user else None
        await callback.message.answer(
            f"💰 موجودی: {wallet.main_balance if wallet else 0:,} تومان",
            reply_markup=wallet_keyboard(),
            parse_mode="HTML",
        )
        return
    if to == "account":
        await callback.message.answer("برای مشاهده حساب از منوی اصلی استفاده کنید.", reply_markup=main_reply_keyboard())
        return
    if to == "referral":
        from app.bot.keyboards.referral import referral_keyboard

        await callback.message.answer("👥 برنامه معرفی", reply_markup=referral_keyboard(), parse_mode="HTML")
        return
    if to == "support":
        from app.bot.keyboards.support import support_keyboard
        from app.bot.utils import services

        svc = services(session, __import__("app.config", fromlist=["get_settings"]).get_settings())
        indirect = await svc["settings"].get("support_indirect_url")
        community = await svc["settings"].get("support_community_url")
        await callback.message.answer(
            "🤙 پشتیبانی", reply_markup=support_keyboard(indirect, community), parse_mode="HTML"
        )
        return
    if to == "tracking":
        from app.bot.states import TrackingStates

        await state.set_state(TrackingStates.code)
        await callback.message.answer("🔍 کد پیگیری را ارسال کنید:")
        return
    if to == "trust":
        await callback.message.answer("برای مشاهده صفحه اعتماد از منوی اصلی استفاده کنید.")
        return
    if to == "admin":
        from app.bot.keyboards.admin import admin_menu_keyboard
        from app.bot.utils import services

        svc = services(session, __import__("app.config", fromlist=["get_settings"]).get_settings())
        identity = await svc["admin"].resolve(callback.from_user.id)
        if identity is None:
            await callback.answer("دسترسی ندارید", show_alert=True)
            return
        await callback.message.answer("🛠 پنل مدیریت", reply_markup=admin_menu_keyboard(), parse_mode="HTML")
        return
    await callback.message.answer("منوی اصلی", reply_markup=main_reply_keyboard())
