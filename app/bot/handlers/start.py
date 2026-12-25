from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from app.bot.keyboards.common import main_reply_keyboard
from app.bot.utils import services, show_main_menu
from app.config import get_settings

router = Router(name="start")


@router.message(CommandStart())
async def start(message: Message, state: FSMContext, session, telegram_user) -> None:
    await state.clear()
    settings = get_settings()
    svc = services(session, settings)
    start_param = None
    if message.text and " " in message.text:
        start_param = message.text.split(maxsplit=1)[1].strip()
    registration = await svc["users"].register(
        telegram_id=telegram_user.id,
        first_name=telegram_user.first_name or "",
        last_name=telegram_user.last_name,
        username=telegram_user.username,
        language_code=telegram_user.language_code,
        start_param=start_param,
    )
    user = registration.user
    created = registration.created
    await svc["users"].touch(user.id)
    text = await svc["settings"].get("welcome_text")
    if created and start_param:
        text = f"{text}\n\n✦ ثبت‌نام شما با لینک معرف انجام شد."
    await message.answer(
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"STARINO\n"
        f"━━━━━━━━━━━━━━━━━━━━\n\n"
        f"{text}\n\n"
        f"👤 {user.first_name or 'کاربر'}\n"
        f"🆔 {user.telegram_id}\n\n"
        f"از منوی زیر یک بخش را انتخاب کنید.",
        reply_markup=main_reply_keyboard(),
        parse_mode="HTML",
    )
    if created:
        await show_main_menu(message, user)


@router.message(Command("menu"))
async def menu(message: Message, state: FSMContext, session) -> None:
    await state.clear()
    await show_main_menu(message)


@router.message(F.text == "🛒 خرید محصول")
async def menu_shop(message: Message, state: FSMContext, session) -> None:
    await state.clear()
    from app.bot.keyboards.shop import categories_keyboard

    services(session, get_settings())
    from app.repositories.catalog_repository import CatalogRepository

    cats = await CatalogRepository(session).categories(active_only=True)
    await message.answer(
        "━━━━━━━━━━━━━━━━━━━━\n"
        "✦ فروشگاه STARINO\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "یک دسته‌بندی را انتخاب کنید:",
        reply_markup=categories_keyboard(cats),
        parse_mode="HTML",
    )


@router.message(F.text == "➕ افزایش موجودی")
async def menu_wallet(message: Message, state: FSMContext, session) -> None:
    await state.clear()
    from app.bot.keyboards.wallet import wallet_keyboard
    from app.bot.utils import services

    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(message.from_user.id)
    if user is None:
        await message.answer("ابتدا /start را بزنید.")
        return
    wallet = await svc["wallet"].get(user.id)
    await message.answer(
        "━━━━━━━━━━━━━━━━━━━━\n"
        "WALLET · STARINO\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"💰 موجودی اصلی: {wallet.main_balance:,} تومان\n"
        f"🏷 اعتبار تخفیف: {wallet.discount_balance:,} تومان",
        reply_markup=wallet_keyboard(),
        parse_mode="HTML",
    )


@router.message(F.text == "💰 حساب کاربری")
async def menu_account(message: Message, state: FSMContext, session) -> None:
    await state.clear()
    from app.bot.keyboards.account import account_keyboard
    from app.bot.utils import services

    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(message.from_user.id)
    if user is None:
        await message.answer("ابتدا /start را بزنید.")
        return
    wallet = await svc["wallet"].get(user.id)
    referral_stats = await svc["referrals"].stats(user.id)
    recent, _ = await svc["orders"].recent(user.id, per_page=3)
    text = (
        "━━━━━━━━━━━━━━━━━━━━\n"
        "ACCOUNT · STARINO\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"👤 {user.first_name} {user.last_name or ''}\n"
        f"✦ @{user.username or '—'}\n"
        f"ID  {user.telegram_id}\n"
        f"📞 {user.phone_number or 'ثبت نشده'}\n"
        f"🪪 {await svc['users'].verification_label(user.verification_level)}\n\n"
        f"💰 موجودی اصلی: {wallet.main_balance:,} تومان\n"
        f"🏷 اعتبار تخفیف: {wallet.discount_balance:,} تومان\n\n"
        f"👥 سطح معرفی: {referral_stats.level.name_fa if referral_stats.level else '—'}\n"
        f"⭐ امتیاز: {user.referral_points}\n"
        f"📦 سفارش‌های اخیر: {len(recent)}\n"
    )
    await message.answer(text, reply_markup=account_keyboard(), parse_mode="HTML")


@router.message(F.text == "👥 زیرمجموعه‌گیری")
async def menu_referral(message: Message, state: FSMContext, session) -> None:
    await state.clear()
    from app.bot.keyboards.referral import referral_keyboard

    await message.answer(
        "👥 <b>برنامه معرفی</b>\n\nلینک دعوت شما در بخش آمار قابل کپی است.",
        reply_markup=referral_keyboard(),
        parse_mode="HTML",
    )


@router.message(F.text == "🤙 پشتیبانی")
async def menu_support(message: Message, state: FSMContext, session) -> None:
    await state.clear()
    from app.bot.keyboards.support import support_keyboard
    from app.bot.utils import services

    svc = services(session, get_settings())
    indirect = await svc["settings"].get("support_indirect_url")
    community = await svc["settings"].get("support_community_url")
    await message.answer(
        "🤙 <b>پشتیبانی</b>\n\nیکی از گزینه‌ها را انتخاب کنید:",
        reply_markup=support_keyboard(indirect, community),
        parse_mode="HTML",
    )


@router.message(F.text == "🔍 پیگیری سفارش")
async def menu_tracking(message: Message, state: FSMContext, session) -> None:
    await state.clear()
    from app.bot.states import TrackingStates

    await state.set_state(TrackingStates.code)
    await message.answer("🔍 کد پیگیری سفارش خود را ارسال کنید:", parse_mode="HTML")


@router.message(F.text == "📸 چگونه می‌توانم به شما اعتماد کنم؟")
async def menu_trust(message: Message, state: FSMContext, session) -> None:
    await state.clear()
    from app.bot.utils import services

    svc = services(session, get_settings())
    snapshot = await svc["trust"].snapshot()
    lines = [
        "━━━━━━━━━━━━━━━━━━━━",
        "TRUST · STARINO",
        "━━━━━━━━━━━━━━━━━━━━",
        "",
        f"ℹ️ {snapshot.about}",
        "",
        f"🛠 خدمات:\n{snapshot.services}",
        "",
        f"🔐 امنیت پرداخت:\n{snapshot.payment_security}",
        "",
        f"📞 پشتیبانی: {snapshot.support_hours}",
        "",
        "📊 آمار واقعی:",
        f"• کاربران: {snapshot.total_users}",
        f"• سفارش‌های تکمیل‌شده: {snapshot.completed_orders} از {snapshot.total_orders}",
        f"• نرخ تکمیل: {snapshot.completion_rate}٪",
        f"• نظرات تأییدشده: {snapshot.review_count} (میانگین {snapshot.average_rating:.1f})",
    ]
    if snapshot.official_channels:
        lines.append("📢 <b>کانال‌های رسمی:</b>\n" + "\n".join(f"• {ch}" for ch in snapshot.official_channels) + "\n")
    if snapshot.reviews:
        lines.append("⭐ <b>نظرات مشتریان:</b>")
        for review in snapshot.reviews:
            lines.append(f"• {review.rating}⭐ — {review.text[:120]}")
    await message.answer("\n".join(lines), parse_mode="HTML")
