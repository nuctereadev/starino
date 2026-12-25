from __future__ import annotations

import html
import uuid

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot.callbacks import RefCB
from app.bot.keyboards.referral import referral_keyboard
from app.bot.states import ReferralStates
from app.bot.utils import services
from app.config import get_settings
from app.core.exceptions import StarinoError

router = Router(name="referral")


@router.callback_query(RefCB.filter(F.action == "stats"))
async def referral_stats(callback: CallbackQuery, session) -> None:
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(callback.from_user.id)
    stats = await svc["referrals"].stats(user.id)
    bot_username = get_settings().bot_username
    link = f"https://t.me/{bot_username}?start=ref_{user.telegram_id}" if bot_username else f"ref_{user.telegram_id}"
    text = (
        "━━━━━━━━━━━━━━━━━━━━\n"
        "REFERRAL · STARINO\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"🔗 لینک دعوت:\n<code>{html.escape(link)}</code>\n\n"
        f"دعوت‌شده: {stats.invited}\n"
        f"واجد شرایط: {stats.qualified}\n"
        f"حجم خرید: {stats.volume:,} تومان\n"
        f"سطح: {stats.level.name_fa if stats.level else '—'}\n\n"
        f"قابل برداشت: {stats.claimable:,} تومان\n"
        f"در انتظار: {stats.commission_accrued:,} تومان\n"
        f"برداشت‌شده: {stats.commission_claimed:,} تومان\n\n"
        f"امتیاز: {stats.points}  (در انتظار {stats.pending_points})\n"
    )
    if stats.next_level:
        text += f"سطح بعدی: {stats.next_level.name_fa} (از {stats.next_level.min_volume:,} تومان)\n"
    await callback.message.edit_text(text, reply_markup=referral_keyboard(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(RefCB.filter(F.action == "claim"))
async def referral_claim(callback: CallbackQuery, session) -> None:
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(callback.from_user.id)
    result = await svc["referrals"].claim(user.id)
    await callback.answer(f"{result.amount:,} تومان برداشت شد", show_alert=True)
    await callback.message.answer(
        f"✅ {result.count} کمیسیون برداشت شد. مبلغ: {result.amount:,} تومان", parse_mode="HTML"
    )


@router.callback_query(RefCB.filter(F.action == "codes"))
async def referral_codes(callback: CallbackQuery, session) -> None:
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(callback.from_user.id)
    await svc["referrals"] and None
    from app.repositories.discount_repository import DiscountRepository

    rows = await DiscountRepository(session).user_codes(user.id)
    if not rows:
        await callback.message.edit_text("کد تخفیفی ندارید.", reply_markup=referral_keyboard())
        await callback.answer()
        return
    lines = ["🏷 <b>کدهای تخفیف من</b>\n"]
    for code in rows:
        lines.append(f"• {code.code} | {code.kind.value} | {'فعال' if code.is_active else 'غیرفعال'}")
    await callback.message.edit_text("\n".join(lines), reply_markup=referral_keyboard(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(RefCB.filter(F.action == "coupon"))
async def referral_coupon(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(ReferralStates.coupon_request)
    await state.update_data(coupon_request_id=uuid.uuid4().hex)
    await callback.message.answer("برای ساخت کد تخفیف با امتیاز، «تأیید» را ارسال کنید.")
    await callback.answer()


@router.message(ReferralStates.coupon_request, F.text)
async def referral_coupon_confirm(message: Message, state: FSMContext, session) -> None:
    if (message.text or "").strip() not in {"تأیید", "تایید", "yes", "ok"}:
        await message.answer("برای تأیید «تأیید» را ارسال کنید.")
        return
    data = await state.get_data()
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(message.from_user.id)
    try:
        code, cost = await svc["referrals"].create_coupon_from_points(user.id, data["coupon_request_id"])
    except StarinoError as exc:
        await message.answer(exc.user_message)
        await state.clear()
        return
    await state.clear()
    await message.answer(
        f"✅ کد تخفیف ساخته شد: <code>{code.code}</code>\nهزینه: {cost} امتیاز\nاعتبار تا: {code.expires_at}",
        parse_mode="HTML",
    )


@router.callback_query(RefCB.filter(F.action == "banner"))
async def referral_banner(callback: CallbackQuery, session) -> None:
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(callback.from_user.id)
    stats = await svc["referrals"].stats(user.id)
    bot_username = get_settings().bot_username
    link = f"https://t.me/{bot_username}?start=ref_{user.telegram_id}" if bot_username else ""
    from app.utils.banner import generate_referral_banner

    try:
        image_path = await generate_referral_banner(
            user_first_name=user.first_name,
            referral_link=link,
            invited=stats.invited,
            qualified=stats.qualified,
            tagline=await svc["settings"].get("referral_banner_tagline"),
        )
    except Exception:
        await callback.answer("ساخت بنر ممکن نشد", show_alert=True)
        return
    from aiogram.types import FSInputFile

    await callback.message.answer_photo(photo=FSInputFile(image_path), caption="بنر دعوت شما")
    await callback.answer()


@router.callback_query(RefCB.filter(F.action == "levels"))
async def referral_levels(callback: CallbackQuery, session) -> None:
    svc = services(session, get_settings())
    levels = await svc["referrals"].levels()
    lines = ["📋 <b>سطوح کمیسیون</b>\n"]
    for level in levels:
        maxv = "∞" if level.max_volume is None else f"{level.max_volume:,}"
        lines.append(
            f"سطح {level.level_number}: {level.name_fa} | {level.commission_percent}% | "
            f"حجم {level.min_volume:,} تا {maxv} تومان"
        )
    await callback.message.edit_text("\n".join(lines), reply_markup=referral_keyboard(), parse_mode="HTML")
    await callback.answer()
