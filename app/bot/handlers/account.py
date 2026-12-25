from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot.callbacks import OrderCB, ReviewCB, VerifyCB
from app.bot.keyboards.account import account_keyboard
from app.bot.states import ReviewStates, VerificationStates
from app.bot.utils import services
from app.config import get_settings
from app.core.exceptions import StarinoError
from app.utils.validators import normalize_phone

router = Router(name="account")


@router.callback_query(OrderCB.filter(F.action == "recent"))
async def recent_orders(callback: CallbackQuery, session) -> None:
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(callback.from_user.id)
    rows, total = await svc["orders"].recent(user.id, per_page=8)
    if not rows:
        await callback.message.edit_text("سفارشی ندارید.", reply_markup=account_keyboard())
        await callback.answer()
        return
    lines = ["📦 <b>سفارش‌های اخیر</b>\n"]
    for order in rows:
        lines.append(
            f"• {order.order_number} | {order.total_amount:,} تومان | {order.status.value} | {order.tracking_code}"
        )
    await callback.message.edit_text("\n".join(lines), reply_markup=account_keyboard(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(OrderCB.filter(F.action == "pending"))
async def pending_orders(callback: CallbackQuery, session) -> None:
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(callback.from_user.id)
    rows = await svc["orders"].pending_for_user(user.id)
    if not rows:
        await callback.message.edit_text("سفارش در انتظار ندارید.", reply_markup=account_keyboard())
        await callback.answer()
        return
    lines = ["⏳ <b>سفارش‌های در انتظار</b>\n"]
    for order in rows:
        lines.append(f"• {order.order_number} | {order.total_amount:,} | {order.status.value} | پرداخت: {order.payment_status.value}")
    await callback.message.edit_text("\n".join(lines), reply_markup=account_keyboard(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(OrderCB.filter(F.action == "phone"))
async def phone_prompt(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.message.answer("📱 شماره تلفن خود را ارسال کنید (اختیاری). برای لغو «رد» بفرستید.")
    await state.set_state(VerificationStates.note)  # reuse? We'll handle generic text below
    await state.update_data(phone_mode=True)
    await callback.answer()


@router.callback_query(VerifyCB.filter(F.action == "request"))
async def verification_prompt(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.message.answer("🪪 توضیح درخواست تأیید هویت را ارسال کنید:")
    await state.set_state(VerificationStates.note)
    await state.update_data(phone_mode=False)
    await callback.answer()


@router.message(VerificationStates.note)
async def verification_or_phone_text(message: Message, state: FSMContext, session) -> None:
    data = await state.get_data()
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(message.from_user.id)
    text = (message.text or "").strip()
    if data.get("phone_mode"):
        if text in {"رد", "نه", "skip", "-"}:
            await state.clear()
            await message.answer("عملیات لغو شد.")
            return
        try:
            phone = normalize_phone(text)
        except Exception as exc:
            await message.answer(str(getattr(exc, "user_message", "شماره نامعتبر است.")))
            return
        await svc["users"].set_phone(user.id, phone)
        await state.clear()
        await message.answer("✅ شماره تلفن ثبت شد.")
        return
    try:
        await svc["users"].request_verification(user.id, text)
    except StarinoError as exc:
        await message.answer(exc.user_message)
        return
    await state.clear()
    await message.answer("✅ درخواست تأیید هویت ثبت شد و در انتظار بررسی مدیر است.")


@router.callback_query(ReviewCB.filter(F.action == "start"))
async def review_start(callback: CallbackQuery, callback_data: ReviewCB, state: FSMContext, session) -> None:
    order_id = callback_data.value
    if order_id:
        await state.update_data(review_order_id=order_id)
        await state.set_state(ReviewStates.rating)
        await callback.message.answer("⭐ امتیاز خود را از ۱ تا ۵ انتخاب کنید (عدد ارسال کنید):")
        await callback.answer()
        return
    # ask order id
    await callback.message.answer("شماره سفارش (ID) یا کد پیگیری را برای ثبت نظر ارسال کنید.")
    await state.set_state(ReviewStates.rating)
    await state.update_data(review_order_id=None)
    await callback.answer()


@router.message(ReviewStates.rating)
async def review_rating_text(message: Message, state: FSMContext) -> None:
    try:
        rating = int((message.text or "").strip())
    except ValueError:
        await message.answer("امتیاز باید عدد ۱ تا ۵ باشد.")
        return
    if rating < 1 or rating > 5:
        await message.answer("امتیاز باید بین ۱ و ۵ باشد.")
        return
    await state.update_data(rating=rating)
    await state.set_state(ReviewStates.text)
    await message.answer("📝 نظر خود را بنویسید:")


@router.message(ReviewStates.text)
async def review_text_submit(message: Message, state: FSMContext, session) -> None:
    data = await state.get_data()
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(message.from_user.id)
    order_id = data.get("review_order_id")
    if order_id is None:
        # try tracking code
        await message.answer("شناسه سفارش مشخص نیست.")
        await state.clear()
        return
    try:
        await svc["reviews"].create(user.id, order_id, data["rating"], message.text or "")
    except StarinoError as exc:
        await message.answer(exc.user_message)
        await state.clear()
        return
    await state.clear()
    await message.answer("✅ نظر شما ثبت شد و پس از بررسی منتشر می‌شود.")


@router.callback_query(OrderCB.filter(F.action == "cancel"))
async def cancel_order_callback(callback: CallbackQuery, callback_data: OrderCB, state: FSMContext, session) -> None:
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(callback.from_user.id)
    try:
        await svc["orders"].cancel_unpaid(callback_data.order_id, user_id=user.id, reason="لغو توسط کاربر")
    except StarinoError as exc:
        await callback.answer(exc.user_message, show_alert=True)
        return
    await callback.answer("سفارش لغو شد", show_alert=True)
    await callback.message.answer("✅ سفارش لغو شد و ذخایر آن آزاد شد.")
    await state.clear()
