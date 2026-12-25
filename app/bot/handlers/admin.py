from __future__ import annotations

from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot.callbacks import AdminCB
from app.bot.keyboards.admin import admin_back_keyboard, admin_menu_keyboard
from app.bot.states import AdminStates
from app.bot.utils import services
from app.config import get_settings
from app.core.enums import AdminRole, OrderStatus, PaymentStatus
from app.core.exceptions import StarinoError
from app.utils.text import h

router = Router(name="admin")


def _identity(data):
    return data.get("admin_identity")


async def _guard(callback_or_message, data) -> bool:
    identity = _identity(data)
    if identity is None:
        if isinstance(callback_or_message, CallbackQuery):
            await callback_or_message.answer("دسترسی ندارید", show_alert=True)
        else:
            await callback_or_message.answer("دسترسی ندارید")
        return False
    return True


@router.message(F.text.startswith("/admin"))
async def admin_command(message: Message, state: FSMContext, session, data) -> None:
    await state.clear()
    svc = services(session, get_settings())
    identity = await svc["admin"].resolve(message.from_user.id)
    if identity is None:
        await message.answer("دسترسی ندارید.")
        return
    data["admin_identity"] = identity
    await message.answer("پنل مدیریت STARINO", reply_markup=admin_menu_keyboard(), parse_mode="HTML")


@router.callback_query(AdminCB.filter(F.action == "menu"))
async def admin_menu(callback: CallbackQuery, data) -> None:
    if not await _guard(callback, data):
        return
    await callback.message.edit_text("پنل مدیریت STARINO", reply_markup=admin_menu_keyboard(), parse_mode="HTML")
    await callback.answer()


# ---------------- Dashboard
@router.callback_query(AdminCB.filter(F.action == "dashboard"))
async def admin_dashboard(callback: CallbackQuery, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    stats = await svc["admin"].dashboard()
    text = (
        "━━━━━━━━━━━━━━━━━━━━\n"
        "DASHBOARD · STARINO\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"👥 کاربران: {stats.total_users} (امروز {stats.new_users_today})\n"
        f"📦 سفارش‌ها: {stats.total_orders}\n"
        f"✓ تکمیل: {stats.completed_orders}\n"
        f"⏳ در انتظار: {stats.pending_orders}\n"
        f"💰 فروش: {stats.total_sales:,} تومان\n"
        f"📈 سود: {stats.total_profit:,} تومان\n"
        f"💳 پرداخت تأییدشده: {stats.verified_payments:,} تومان\n"
        f"🧾 پرداخت در انتظار: {stats.payments_awaiting_review}\n"
        f"🎫 تیکت باز: {stats.open_tickets}\n"
        f"⭐ نظر در انتظار: {stats.pending_reviews}\n"
        f"🪪 تأیید در انتظار: {stats.pending_verifications}\n"
    )
    await callback.message.edit_text(text, reply_markup=admin_back_keyboard(), parse_mode="HTML")
    await callback.answer()


# ---------------- Users
@router.callback_query(AdminCB.filter(F.action == "users"))
async def admin_users(callback: CallbackQuery, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.user_search)
    await callback.message.answer("جستجوی کاربر: شناسه تلگرام، نام کاربری یا شماره تلفن را ارسال کنید.")
    await callback.answer()


@router.message(AdminStates.user_search)
async def admin_user_search_text(message: Message, state: FSMContext, session, data) -> None:
    if not await _guard(message, data):
        return
    await state.clear()
    svc = services(session, get_settings())
    users = await svc["users"].search(message.text or "")
    if not users:
        await message.answer("کاربری پیدا نشد.")
        return
    for user in users[:10]:
        from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

        from app.bot.callbacks import AdminCB

        await message.answer(
            f"👤 {h(user.first_name)} (@{h(user.username or '—')})\nID: {user.telegram_id}\nتأیید: {user.verification_level} | مسدود: {user.is_blocked}",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="مشاهده کامل", callback_data=AdminCB(action="user", id=user.id).pack())]
                ]
            ),
            parse_mode="HTML",
        )


@router.callback_query(AdminCB.filter(F.action == "user"))
async def admin_user_detail(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    _identity(data)
    user = await svc["users"].get_by_id(callback_data.id)
    wallet = await svc["wallet"].get(user.id)
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    buttons = [
        [InlineKeyboardButton(text="📦 سفارش‌ها", callback_data=AdminCB(action="user_orders", id=user.id).pack())],
        [InlineKeyboardButton(text="💳 پرداخت‌ها", callback_data=AdminCB(action="user_payments", id=user.id).pack())],
        [InlineKeyboardButton(text="📜 تراکنش‌ها", callback_data=AdminCB(action="user_tx", id=user.id).pack())],
        [InlineKeyboardButton(text="👥 معرفی", callback_data=AdminCB(action="user_referral", id=user.id).pack())],
    ]
    if user.is_blocked:
        buttons.append([InlineKeyboardButton(text="✓ رفع مسدودی", callback_data=AdminCB(action="user_unblock", id=user.id).pack())])
    else:
        buttons.append([InlineKeyboardButton(text="✕ مسدودسازی", callback_data=AdminCB(action="user_block", id=user.id).pack())])
    # verification pending
    from app.repositories.user_repository import UserRepository

    pending = await UserRepository(session).pending_verification(user.id)
    if pending is not None:
        buttons.append([InlineKeyboardButton(text="✓ تأیید هویت", callback_data=AdminCB(action="verify_approve", id=pending.id).pack())])
        buttons.append([InlineKeyboardButton(text="✕ رد هویت", callback_data=AdminCB(action="verify_reject", id=pending.id).pack())])
    buttons.append([InlineKeyboardButton(text="💰 اصلاح کیف پول", callback_data=AdminCB(action="wallet_adjust", id=user.id).pack())])
    buttons.append([InlineKeyboardButton(text="← پنل", callback_data=AdminCB(action="menu").pack())])
    text = (
        "━━━━━━━━━━━━━━━━━━━━\n"
        "USER PROFILE\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"👤 {h(user.first_name)} {h(user.last_name or '')}\n"
        f"✦ @{h(user.username or '—')}\n"
        f"ID {user.telegram_id}\n"
        f"📞 {h(user.phone_number or '—')}\n"
        f"🪪 {await svc['users'].verification_label(user.verification_level)}\n"
        f"💰 {wallet.main_balance:,} T\n"
        f"🏷 {wallet.discount_balance:,} T\n"
        f"⭐ امتیاز: {user.referral_points}\n"
        f"🚫 مسدود: {'بله' if user.is_blocked else 'خیر'}\n"
    )
    await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "user_block"))
async def admin_user_block(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    await svc["admin"].set_blocked(identity, callback_data.id, True, "admin action")
    await callback.answer("کاربر مسدود شد", show_alert=True)
    await callback.message.answer("✓ کاربر مسدود شد.")


@router.callback_query(AdminCB.filter(F.action == "user_unblock"))
async def admin_user_unblock(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    await svc["admin"].set_blocked(identity, callback_data.id, False, None)
    await callback.answer("مسدودی رفع شد", show_alert=True)
    await callback.message.answer("✓ مسدودی رفع شد.")


@router.callback_query(AdminCB.filter(F.action == "verify_approve"))
async def admin_verify_approve(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    await svc["admin"].decide_verification(identity, callback_data.id, approve=True)
    await callback.answer("تأیید شد", show_alert=True)


@router.callback_query(AdminCB.filter(F.action == "verify_reject"))
async def admin_verify_reject(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    await svc["admin"].decide_verification(identity, callback_data.id, approve=False)
    await callback.answer("رد شد", show_alert=True)


@router.callback_query(AdminCB.filter(F.action == "user_orders"))
async def admin_user_orders(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    orders = await svc["orders"].admin_latest(limit=20)
    orders = [o for o in orders if o.user_id == callback_data.id]
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    lines = ["📦 سفارش‌های کاربر\n"]
    buttons = []
    for o in orders[:15]:
        lines.append(f"• {o.order_number} | {o.total_amount:,} | {o.status.value}")
        buttons.append([InlineKeyboardButton(text=o.order_number, callback_data=AdminCB(action="order", id=o.id).pack())])
    buttons.append([InlineKeyboardButton(text="← بازگشت", callback_data=AdminCB(action="user", id=callback_data.id).pack())])
    await callback.message.edit_text("\n".join(lines) if orders else "سفارشی ندارد.", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "user_payments"))
async def admin_user_payments(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    payments = await svc["payments"].recent_for_user(callback_data.id, limit=20)
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    lines = ["💳 پرداخت‌های کاربر\n"]
    buttons = []
    for p in payments:
        lines.append(f"• {p.id} | {p.amount:,} | {p.status.value}")
        buttons.append([InlineKeyboardButton(text=f"Payment {p.id}", callback_data=AdminCB(action="payment", id=p.id).pack())])
    buttons.append([InlineKeyboardButton(text="← بازگشت", callback_data=AdminCB(action="user", id=callback_data.id).pack())])
    await callback.message.edit_text("\n".join(lines) if payments else "پرداختی ندارد.", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "user_tx"))
async def admin_user_tx(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    from app.repositories.wallet_repository import WalletRepository

    await svc["wallet"].get(callback_data.id)
    rows, _ = await WalletRepository(session).transactions(callback_data.id, limit=20)
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    lines = ["📜 تراکنش‌ها\n"]
    for tx in rows:
        lines.append(f"{'+' if tx.direction.value == 'credit' else '-'}{tx.amount:,} | {tx.transaction_type.value}")
    buttons = [[InlineKeyboardButton(text="← بازگشت", callback_data=AdminCB(action="user", id=callback_data.id).pack())]]
    await callback.message.edit_text("\n".join(lines) if rows else "تراکنشی ندارد.", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "user_referral"))
async def admin_user_referral(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    stats = await svc["referrals"].stats(callback_data.id)
    await callback.message.edit_text(
        f"👥 معرفی کاربر {callback_data.id}\n\n"
        f"دعوت‌شده: {stats.invited}\n"
        f"واجد شرایط: {stats.qualified}\n"
        f"حجم: {stats.volume:,}\n"
        f"سطح: {stats.level.name_fa if stats.level else '—'}\n"
        f"قابل برداشت: {stats.claimable:,}\n"
        f"امتیاز: {stats.points}",
        reply_markup=admin_back_keyboard(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "wallet_adjust"))
async def admin_wallet_adjust_prompt(callback: CallbackQuery, callback_data: AdminCB, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.wallet_adjust_amount)
    await state.update_data(wallet_user_id=callback_data.id, wallet_credit=True)
    await callback.message.answer("مبلغ (تومان) را ارسال کنید. برای کسر، پیام را با علامت - شروع کنید.")
    await callback.answer()


@router.message(AdminStates.wallet_adjust_amount)
async def admin_wallet_adjust_amount(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    credit = True
    if text.startswith("-"):
        credit = False
        text = text[1:].strip()
    try:
        amount = int(text.replace(",", ""))
    except ValueError:
        await message.answer("مبلغ نامعتبر است.")
        return
    if amount <= 0:
        await message.answer("مبلغ باید بزرگ‌تر از صفر باشد.")
        return
    await state.update_data(wallet_amount=amount, wallet_credit=credit)
    await state.set_state(AdminStates.wallet_adjust_reason)
    await message.answer("دلیل اصلاح را ارسال کنید:")


@router.message(AdminStates.wallet_adjust_reason)
async def admin_wallet_adjust_reason(message: Message, state: FSMContext, session, data) -> None:
    if not await _guard(message, data):
        return
    state_data = await state.get_data()
    reason = (message.text or "").strip()
    if len(reason) < 3:
        await message.answer("دلیل باید حداقل ۳ کاراکتر باشد.")
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    try:
        await svc["admin"].adjust_wallet(
            identity,
            user_id=state_data["wallet_user_id"],
            credit=state_data["wallet_credit"],
            amount=state_data["wallet_amount"],
            reason=reason,
            request_id=None,
        )
    except StarinoError as exc:
        await message.answer(exc.user_message)
        await state.clear()
        return
    await state.clear()
    await message.answer("✓ اصلاح کیف پول انجام شد.")


# ---------------- Catalog
@router.callback_query(AdminCB.filter(F.action == "catalog"))
async def admin_catalog(callback: CallbackQuery, data, session) -> None:
    if not await _guard(callback, data):
        return
    from app.repositories.catalog_repository import CatalogRepository

    categories = await CatalogRepository(session).categories(active_only=False)
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    buttons = []
    for cat in categories:
        buttons.append(
            [
                InlineKeyboardButton(text=f"{'✓' if cat.is_active else '✕'} {cat.title_fa}", callback_data=AdminCB(action="category", id=cat.id).pack()),
                InlineKeyboardButton(text="محصولات", callback_data=AdminCB(action="category_products", id=cat.id).pack()),
            ]
        )
    buttons.append([InlineKeyboardButton(text="➕ دسته‌بندی جدید", callback_data=AdminCB(action="category_create").pack())])
    buttons.append([InlineKeyboardButton(text="← پنل", callback_data=AdminCB(action="menu").pack())])
    lines = ["🛍 دسته‌بندی‌ها\n"]
    for cat in categories:
        lines.append(f"• {cat.id}: {cat.title_fa} ({'فعال' if cat.is_active else 'غیرفعال'})")
    await callback.message.edit_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "category"))
async def admin_category_toggle(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    await svc["admin"].toggle_category(identity, callback_data.id)
    await callback.answer("وضعیت دسته‌بندی تغییر کرد", show_alert=True)
    # refresh
    await admin_catalog(callback, data, session)


@router.callback_query(AdminCB.filter(F.action == "category_products"))
async def admin_category_products(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    from app.repositories.catalog_repository import CatalogRepository

    products, total = await CatalogRepository(session).products(category_id=callback_data.id, active_only=False, limit=30)
    buttons = []
    for p in products:
        buttons.append([InlineKeyboardButton(text=f"{'✓' if p.is_active else '✕'} {p.name_fa} | {p.price:,}", callback_data=AdminCB(action="product", id=p.id).pack())])
    buttons.append([InlineKeyboardButton(text="➕ محصول جدید", callback_data=AdminCB(action="product_create", id=callback_data.id).pack())])
    buttons.append([InlineKeyboardButton(text="← دسته‌بندی‌ها", callback_data=AdminCB(action="catalog").pack())])
    await callback.message.edit_text(f"محصولات دسته {callback_data.id}\nتعداد: {total}", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "product"))
async def admin_product_detail(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    from app.repositories.catalog_repository import CatalogRepository

    product = await CatalogRepository(session).get_product(callback_data.id)
    if product is None:
        await callback.answer("محصول پیدا نشد", show_alert=True)
        return
    buttons = [
        [InlineKeyboardButton(text="فعال/غیرفعال", callback_data=AdminCB(action="product_toggle", id=product.id).pack())],
        [InlineKeyboardButton(text="قیمت", callback_data=AdminCB(action="product_price", id=product.id).pack())],
        [InlineKeyboardButton(text="تعداد", callback_data=AdminCB(action="product_qty", id=product.id).pack())],
        [InlineKeyboardButton(text="تأمین‌کننده", callback_data=AdminCB(action="product_supplier", id=product.id).pack())],
        [InlineKeyboardButton(text="حذف", callback_data=AdminCB(action="product_delete", id=product.id).pack())],
        [InlineKeyboardButton(text="← محصولات", callback_data=AdminCB(action="category_products", id=product.category_id).pack())],
    ]
    text = (
        f"🛍 {h(product.name_fa)}\n"
        f"ID {product.id}\n"
        f"قیمت: {product.price:,}\n"
        f"هزینه: {product.cost_price:,}\n"
        f"تعداد: {product.min_quantity}–{product.max_quantity}\n"
        f"مقصد: {h(product.destination_label_fa)}\n"
        f"تحویل: {product.delivery_mode.value if hasattr(product.delivery_mode, 'value') else product.delivery_mode}\n"
        f"تأمین‌کننده: {product.supplier_id}\n"
        f"وضعیت: {'فعال' if product.is_active else 'غیرفعال'}\n"
    )
    await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "product_toggle"))
async def admin_product_toggle(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    await svc["admin"].toggle_product(identity, callback_data.id)
    await callback.answer("وضعیت محصول تغییر کرد", show_alert=True)
    await admin_product_detail(callback, callback_data, data, session)


@router.callback_query(AdminCB.filter(F.action == "product_delete"))
async def admin_product_delete(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    await svc["admin"].deactivate_product(identity, callback_data.id)
    await callback.answer("محصول غیرفعال شد", show_alert=True)
    await callback.message.answer("✓ محصول غیرفعال شد.")


@router.callback_query(AdminCB.filter(F.action == "product_price"))
async def admin_product_price_prompt(callback: CallbackQuery, callback_data: AdminCB, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.product_price)
    await state.update_data(product_id=callback_data.id)
    await callback.message.answer("قیمت جدید و هزینه را به صورت `قیمت,هزینه` ارسال کنید. مثال: 1000,600")
    await callback.answer()


@router.message(AdminStates.product_price)
async def admin_product_price_text(message: Message, state: FSMContext, session, data) -> None:
    if not await _guard(message, data):
        return
    state_data = await state.get_data()
    parts = (message.text or "").replace(" ", "").split(",")
    try:
        price = int(parts[0])
        cost = int(parts[1]) if len(parts) > 1 else None
    except ValueError:
        await message.answer("فرمت نامعتبر است.")
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    try:
        await svc["admin"].update_product_price(identity, state_data["product_id"], price, cost)
    except StarinoError as exc:
        await message.answer(exc.user_message)
        await state.clear()
        return
    await state.clear()
    await message.answer("✓ قیمت محصول به‌روزرسانی شد.")


@router.callback_query(AdminCB.filter(F.action == "product_qty"))
async def admin_product_qty_prompt(callback: CallbackQuery, callback_data: AdminCB, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.product_min)
    await state.update_data(product_id=callback_data.id)
    await callback.message.answer("حداقل و حداکثر تعداد را به صورت `min,max` ارسال کنید. مثال: 1,10")
    await callback.answer()


@router.message(AdminStates.product_min)
async def admin_product_qty_text(message: Message, state: FSMContext, session, data) -> None:
    if not await _guard(message, data):
        return
    parts = (message.text or "").replace(" ", "").split(",")
    try:
        min_q = int(parts[0])
        max_q = int(parts[1]) if len(parts) > 1 else min_q
    except ValueError:
        await message.answer("فرمت نامعتبر است.")
        return
    state_data = await state.get_data()
    svc = services(session, get_settings())
    identity = _identity(data)
    try:
        await svc["admin"].update_product_quantity(identity, state_data["product_id"], min_q, max_q)
    except StarinoError as exc:
        await message.answer(exc.user_message)
        await state.clear()
        return
    await state.clear()
    await message.answer("✓ محدوده تعداد به‌روزرسانی شد.")


@router.callback_query(AdminCB.filter(F.action == "product_supplier"))
async def admin_product_supplier_prompt(callback: CallbackQuery, callback_data: AdminCB, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.product_supplier)
    await state.update_data(product_id=callback_data.id)
    await callback.message.answer("شناسه تأمین‌کننده را ارسال کنید (یا 0 برای حذف):")
    await callback.answer()


@router.message(AdminStates.product_supplier)
async def admin_product_supplier_text(message: Message, state: FSMContext, session, data) -> None:
    if not await _guard(message, data):
        return
    text = (message.text or "").strip()
    try:
        supplier_id = int(text)
    except ValueError:
        await message.answer("شناسه نامعتبر است.")
        return
    if supplier_id == 0:
        supplier_id = None
    state_data = await state.get_data()
    svc = services(session, get_settings())
    identity = _identity(data)
    try:
        await svc["admin"].update_product_supplier(identity, state_data["product_id"], supplier_id)
    except StarinoError as exc:
        await message.answer(exc.user_message)
        await state.clear()
        return
    await state.clear()
    await message.answer("✓ تأمین‌کننده محصول به‌روزرسانی شد.")


# ---------------- Orders
@router.callback_query(AdminCB.filter(F.action == "orders"))
async def admin_orders(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    status_filter = callback_data.value or None

    status = None
    if status_filter:
        try:
            status = OrderStatus(status_filter)
        except ValueError:
            status = None
    orders = await svc["orders"].admin_latest(status=status, limit=15)
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    buttons = []
    for o in orders:
        buttons.append([InlineKeyboardButton(text=f"{o.order_number} | {o.total_amount:,} | {o.status.value}", callback_data=AdminCB(action="order", id=o.id).pack())])
    # filters
    buttons.append([
        InlineKeyboardButton(text="همه", callback_data=AdminCB(action="orders", value="").pack()),
        InlineKeyboardButton(text="در انتظار", callback_data=AdminCB(action="orders", value="awaiting_payment").pack()),
    ])
    buttons.append([
        InlineKeyboardButton(text="پرداخت‌شده", callback_data=AdminCB(action="orders", value="paid").pack()),
        InlineKeyboardButton(text="تکمیل", callback_data=AdminCB(action="orders", value="completed").pack()),
    ])
    buttons.append([
        InlineKeyboardButton(text="بازگشت وجه", callback_data=AdminCB(action="orders", value="refunded").pack()),
    ])
    buttons.append([InlineKeyboardButton(text="← پنل", callback_data=AdminCB(action="menu").pack())])
    await callback.message.edit_text(f"سفارش‌ها ({len(orders)})", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "order"))
async def admin_order_detail(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    from app.repositories.order_repository import OrderRepository

    order = await OrderRepository(session).get_by_id(callback_data.id)
    if order is None:
        await callback.answer("سفارش پیدا نشد", show_alert=True)
        return
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    item = order.items[0] if order.items else None
    buttons = []
    if order.status.value in {"paid", "processing", "manual_pending"}:
        buttons.append([InlineKeyboardButton(text="✓ تحویل دستی", callback_data=AdminCB(action="order_deliver", id=order.id).pack())])
        buttons.append([InlineKeyboardButton(text="✕ ناموفق", callback_data=AdminCB(action="order_fail", id=order.id).pack())])
    if order.status.value != "refunded" and order.status.value != "awaiting_payment":
        buttons.append([InlineKeyboardButton(text="↩ بازگشت وجه", callback_data=AdminCB(action="order_refund", id=order.id).pack())])
    if order.status.value == "awaiting_payment":
        buttons.append([InlineKeyboardButton(text="✕ لغو", callback_data=AdminCB(action="order_cancel", id=order.id).pack())])
    buttons.append([InlineKeyboardButton(text="📜 تاریخچه", callback_data=AdminCB(action="order_history", id=order.id).pack())])
    buttons.append([InlineKeyboardButton(text="↻ تلاش تحویل", callback_data=AdminCB(action="order_retry", id=order.id).pack())])
    buttons.append([InlineKeyboardButton(text="← سفارش‌ها", callback_data=AdminCB(action="orders").pack())])
    text = (
        f"📦 {order.order_number}\n"
        f"کد پیگیری: {order.tracking_code}\n"
        f"کاربر: {order.user_id}\n"
        f"محصول: {item.product_name if item else '—'}\n"
        f"تعداد: {item.quantity if item else '—'}\n"
        f"مبلغ: {order.total_amount:,}\n"
        f"وضعیت: {order.status.value}\n"
        f"پرداخت: {order.payment_status.value}\n"
        f"تحویل: {order.delivery_status.value}\n"
        f"تأمین‌کننده: {order.external_order_id or '—'}\n"
    )
    await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "order_deliver"))
async def admin_order_deliver(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    try:
        await svc["admin"].mark_delivered(identity, callback_data.id, None)
    except StarinoError as exc:
        await callback.answer(exc.user_message, show_alert=True)
        return
    await callback.answer("سفارش تکمیل شد", show_alert=True)


@router.callback_query(AdminCB.filter(F.action == "order_fail"))
async def admin_order_fail_prompt(callback: CallbackQuery, callback_data: AdminCB, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.order_fail_reason)
    await state.update_data(order_fail_id=callback_data.id)
    await callback.message.answer("دلیل ناموفق‌بودن را ارسال کنید:")
    await callback.answer()


@router.message(AdminStates.order_fail_reason)
async def admin_order_fail_text(message: Message, state: FSMContext, session, data) -> None:
    if not await _guard(message, data):
        return
    state_data = await state.get_data()
    reason = (message.text or "").strip()
    svc = services(session, get_settings())
    identity = _identity(data)
    try:
        await svc["admin"].mark_failed(identity, state_data["order_fail_id"], reason)
    except StarinoError as exc:
        await message.answer(exc.user_message)
        await state.clear()
        return
    await state.clear()
    await message.answer("✓ سفارش ناموفق علامت‌گذاری شد.")


@router.callback_query(AdminCB.filter(F.action == "order_refund"))
async def admin_order_refund_prompt(callback: CallbackQuery, callback_data: AdminCB, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.order_refund_reason)
    await state.update_data(refund_order_id=callback_data.id, reject_payment_id=None)
    await callback.message.answer("دلیل بازگشت وجه را ارسال کنید:")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "order_cancel"))
async def admin_order_cancel(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    try:
        await svc["orders"].cancel_unpaid(callback_data.id, admin_id=_identity(data).telegram_id, reason="لغو توسط مدیر")
    except StarinoError as exc:
        await callback.answer(exc.user_message, show_alert=True)
        return
    await callback.answer("سفارش لغو شد", show_alert=True)


@router.callback_query(AdminCB.filter(F.action == "order_history"))
async def admin_order_history(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    history = await svc["orders"].history(callback_data.id)
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    lines = ["📜 تاریخچه سفارش\n"]
    for entry in history:
        lines.append(f"{entry.created_at.strftime('%Y-%m-%d %H:%M')} | {entry.status.value} | {entry.note or ''}")
    await callback.message.edit_text("\n".join(lines) if history else "تاریخچه‌ای ندارد.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="← سفارش", callback_data=AdminCB(action="order", id=callback_data.id).pack())]]), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "order_retry"))
async def admin_order_retry(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    from app.services.delivery_service import DeliveryService

    outcome = await DeliveryService(session, get_settings()).sync_one(callback_data.id)
    await callback.answer(f"وضعیت: {outcome.state.value}", show_alert=True)


# ---------------- Payments
@router.callback_query(AdminCB.filter(F.action == "payments"))
async def admin_payments(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    status_filter = callback_data.value or None

    status = None
    if status_filter:
        try:
            status = PaymentStatus(status_filter)
        except ValueError:
            status = None
    if status == PaymentStatus.AWAITING_REVIEW:
        payments = await svc["payments"].pending_manual(limit=20)
    else:
        payments = await svc["payments"].recent_for_user(0, limit=0) if False else []
        # fallback: show awaiting review only for safety
        payments = await svc["payments"].pending_manual(limit=20)
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    buttons = []
    for p in payments:
        buttons.append([InlineKeyboardButton(text=f"{p.id} | {p.amount:,} | {p.status.value}", callback_data=AdminCB(action="payment", id=p.id).pack())])
    buttons.append([InlineKeyboardButton(text="← پنل", callback_data=AdminCB(action="menu").pack())])
    await callback.message.edit_text(f"پرداخت‌های در انتظار بررسی: {len(payments)}", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "payment"))
async def admin_payment_detail(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    payment = await svc["payments"].get_for_admin(callback_data.id)
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    buttons = []
    if payment.status.value == "awaiting_review":
        buttons.append([InlineKeyboardButton(text="✓ تأیید", callback_data=AdminCB(action="payment_approve", id=payment.id).pack())])
        buttons.append([InlineKeyboardButton(text="✕ رد", callback_data=AdminCB(action="payment_reject", id=payment.id).pack())])
    if payment.receipt_file_id:
        buttons.append([InlineKeyboardButton(text="📄 مشاهده رسید", callback_data=AdminCB(action="payment_receipt", id=payment.id).pack())])
    buttons.append([InlineKeyboardButton(text="← پرداخت‌ها", callback_data=AdminCB(action="payments").pack())])
    text = (
        f"💳 پرداخت {payment.id}\n"
        f"کاربر: {payment.user_id}\n"
        f"سفارش: {payment.order_id}\n"
        f"مبلغ: {payment.amount:,}\n"
        f"روش: {payment.method.value}\n"
        f"درگاه: {payment.provider}\n"
        f"وضعیت: {payment.status.value}\n"
        f"مرجع: {payment.provider_ref or '—'}\n"
        f"هش: {payment.transaction_hash or '—'}\n"
    )
    await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "payment_approve"))
async def admin_payment_approve(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    try:
        await svc["admin"].approve_payment(identity, callback_data.id, None)
    except StarinoError as exc:
        await callback.answer(exc.user_message, show_alert=True)
        return
    await callback.answer("پرداخت تأیید شد", show_alert=True)


@router.callback_query(AdminCB.filter(F.action == "payment_reject"))
async def admin_payment_reject_prompt(callback: CallbackQuery, callback_data: AdminCB, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.order_refund_reason)
    await state.update_data(reject_payment_id=callback_data.id, refund_order_id=None)
    await callback.message.answer("دلیل رد پرداخت را ارسال کنید:")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "payment_receipt"))
async def admin_payment_receipt(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    payment = await svc["payments"].get_for_admin(callback_data.id)
    if payment.receipt_file_id:
        if payment.receipt_file_type == "photo":
            await callback.message.answer_photo(photo=payment.receipt_file_id, caption=f"رسید پرداخت {payment.id}")
        else:
            await callback.message.answer_document(document=payment.receipt_file_id, caption=f"رسید پرداخت {payment.id}")
    await callback.answer()


# ---------------- Support
@router.callback_query(AdminCB.filter(F.action == "support"))
async def admin_support(callback: CallbackQuery, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    tickets = await svc["support"].open_tickets(limit=20)
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    buttons = []
    for t in tickets:
        buttons.append([InlineKeyboardButton(text=f"{t.ticket_number} | {t.status.value}", callback_data=AdminCB(action="ticket", id=t.id).pack())])
    buttons.append([InlineKeyboardButton(text="← پنل", callback_data=AdminCB(action="menu").pack())])
    await callback.message.edit_text(f"تیکت‌های باز: {len(tickets)}", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "ticket"))
async def admin_ticket_detail(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    thread = await svc["support"].get_for_admin(callback_data.id)
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    lines = [f"🎫 {thread.ticket.ticket_number} | {thread.ticket.status.value}\n"]
    for msg in thread.messages:
        sender = "کاربر" if msg.sender_type.value == "user" else "ادمین"
        lines.append(f"[{sender}] {msg.text}")
    buttons = [
        [InlineKeyboardButton(text="پاسخ", callback_data=AdminCB(action="ticket_reply", id=thread.ticket.id).pack())],
        [InlineKeyboardButton(text="بستن", callback_data=AdminCB(action="ticket_close", id=thread.ticket.id).pack())],
        [InlineKeyboardButton(text="بازگشایی", callback_data=AdminCB(action="ticket_reopen", id=thread.ticket.id).pack())],
        [InlineKeyboardButton(text="← تیکت‌ها", callback_data=AdminCB(action="support").pack())],
    ]
    await callback.message.edit_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "ticket_reply"))
async def admin_ticket_reply_prompt(callback: CallbackQuery, callback_data: AdminCB, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.ticket_reply)
    await state.update_data(ticket_id=callback_data.id)
    await callback.message.answer("پاسخ خود را ارسال کنید:")
    await callback.answer()


@router.message(AdminStates.ticket_reply)
async def admin_ticket_reply_text(message: Message, state: FSMContext, session, data) -> None:
    if not await _guard(message, data):
        return
    state_data = await state.get_data()
    svc = services(session, get_settings())
    identity = _identity(data)
    try:
        await svc["support"].admin_reply(state_data["ticket_id"], admin_id=identity.admin_id, admin_telegram_id=identity.telegram_id, text=message.text or "")
    except StarinoError as exc:
        await message.answer(exc.user_message)
        await state.clear()
        return
    await state.clear()
    await message.answer("✓ پاسخ ارسال شد.")


@router.callback_query(AdminCB.filter(F.action == "ticket_close"))
async def admin_ticket_close(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    await svc["admin"].close_ticket(identity, callback_data.id)
    await callback.answer("تیکت بسته شد", show_alert=True)


@router.callback_query(AdminCB.filter(F.action == "ticket_reopen"))
async def admin_ticket_reopen(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    await svc["admin"].reopen_ticket(identity, callback_data.id)
    await callback.answer("تیکت بازگشایی شد", show_alert=True)


# ---------------- Reviews
@router.callback_query(AdminCB.filter(F.action == "reviews"))
async def admin_reviews(callback: CallbackQuery, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    reviews = await svc["reviews"].pending(limit=20)
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    buttons = []
    for r in reviews:
        buttons.append([InlineKeyboardButton(text=f"{r.id} | {r.rating}⭐ | {r.text[:40]}", callback_data=AdminCB(action="review", id=r.id).pack())])
    buttons.append([InlineKeyboardButton(text="← پنل", callback_data=AdminCB(action="menu").pack())])
    await callback.message.edit_text(f"نظرات در انتظار: {len(reviews)}", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "review"))
async def admin_review_detail(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    services(session, get_settings())
    from app.repositories.review_repository import ReviewRepository

    review = await ReviewRepository(session).get(callback_data.id)
    if review is None:
        await callback.answer("نظر پیدا نشد", show_alert=True)
        return
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    buttons = [
        [InlineKeyboardButton(text="✓ تأیید", callback_data=AdminCB(action="review_approve", id=review.id).pack())],
        [InlineKeyboardButton(text="✕ رد", callback_data=AdminCB(action="review_reject", id=review.id).pack())],
        [InlineKeyboardButton(text="← نظرات", callback_data=AdminCB(action="reviews").pack())],
    ]
    await callback.message.edit_text(f"⭐ {review.rating}\n{review.text}", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "review_approve"))
async def admin_review_approve(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    await svc["admin"].decide_review(identity, callback_data.id, approve=True)
    await callback.answer("نظر تأیید شد", show_alert=True)


@router.callback_query(AdminCB.filter(F.action == "review_reject"))
async def admin_review_reject(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    await svc["admin"].decide_review(identity, callback_data.id, approve=False)
    await callback.answer("نظر رد شد", show_alert=True)


# ---------------- Referrals
@router.callback_query(AdminCB.filter(F.action == "referrals"))
async def admin_referrals(callback: CallbackQuery, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    levels = await svc["referrals"].list_levels_admin()
    commissions = await svc["admin"].referral_management(limit=10)
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    buttons = []
    for level in levels:
        buttons.append([InlineKeyboardButton(text=f"سطح {level.level_number}: {level.commission_percent}%", callback_data=AdminCB(action="referral_level", id=level.id).pack())])
    buttons.append([InlineKeyboardButton(text="کمیسیون‌ها", callback_data=AdminCB(action="referral_commissions").pack())])
    buttons.append([InlineKeyboardButton(text="← پنل", callback_data=AdminCB(action="menu").pack())])
    lines = ["👥 سطوح معرفی\n"]
    for level in levels:
        maxv = "∞" if level.max_volume is None else f"{level.max_volume:,}"
        lines.append(f"• سطح {level.level_number}: {level.commission_percent}% | {level.min_volume:,}–{maxv}")
    lines.append(f"\nکمیسیون‌های اخیر: {len(commissions)}")
    await callback.message.edit_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "referral_level"))
async def admin_referral_level_prompt(callback: CallbackQuery, callback_data: AdminCB, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.setting_value)
    await state.update_data(referral_level_id=callback_data.id)
    await callback.message.answer("min_volume,max_volume,percent را ارسال کنید. مثال: 0,1000000,5")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "referral_commissions"))
async def admin_referral_commissions(callback: CallbackQuery, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    commissions = await svc["admin"].referral_management(limit=20)
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    lines = ["👥 کمیسیون‌ها\n"]
    for c in commissions:
        lines.append(f"• {c.id} | {c.commission_amount:,} | {c.status.value}")
    await callback.message.edit_text("\n".join(lines) if commissions else "کمیسیونی ندارد.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="← معرفی", callback_data=AdminCB(action="referrals").pack())]]), parse_mode="HTML")
    await callback.answer()


# ---------------- Discounts
@router.callback_query(AdminCB.filter(F.action == "discounts"))
async def admin_discounts(callback: CallbackQuery, data, session) -> None:
    if not await _guard(callback, data):
        return
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    from app.repositories.discount_repository import DiscountRepository

    codes = await DiscountRepository(session).list_codes(limit=20)
    buttons = []
    for code in codes:
        buttons.append([InlineKeyboardButton(text=f"{code.code} | {'فعال' if code.is_active else 'غیرفعال'}", callback_data=AdminCB(action="discount", id=code.id).pack())])
    buttons.append([InlineKeyboardButton(text="➕ کد جدید", callback_data=AdminCB(action="discount_create").pack())])
    buttons.append([InlineKeyboardButton(text="← پنل", callback_data=AdminCB(action="menu").pack())])
    await callback.message.edit_text(f"کدهای تخفیف: {len(codes)}", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "discount"))
async def admin_discount_detail(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    from app.repositories.discount_repository import DiscountRepository

    code = await DiscountRepository(session).get_by_id(callback_data.id)
    if code is None:
        await callback.answer("کد پیدا نشد", show_alert=True)
        return
    buttons = [
        [InlineKeyboardButton(text="غیرفعال‌سازی", callback_data=AdminCB(action="discount_deactivate", id=code.id).pack())],
        [InlineKeyboardButton(text="← کدها", callback_data=AdminCB(action="discounts").pack())],
    ]
    await callback.message.edit_text(f"{code.code}\n{code.kind.value} | {code.percent or code.amount}\nفعال: {code.is_active}", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "discount_create"))
async def admin_discount_create_prompt(callback: CallbackQuery, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.discount_create)
    await callback.message.answer("فرمت: CODE,percent,usage_limit,expiry_days\nمثال: STAR10,10,100,30")
    await callback.answer()


@router.message(AdminStates.discount_create)
async def admin_discount_create_text(message: Message, state: FSMContext, session, data) -> None:
    if not await _guard(message, data):
        return
    parts = [p.strip() for p in (message.text or "").split(",")]
    if len(parts) < 2:
        await message.answer("فرمت نامعتبر است.")
        return
    code_value = parts[0]
    try:
        percent = int(parts[1])
        usage_limit = int(parts[2]) if len(parts) > 2 and parts[2] else None
        expiry_days = int(parts[3]) if len(parts) > 3 and parts[3] else 30
    except ValueError:
        await message.answer("مقادیر نامعتبر هستند.")
        return
    from datetime import timedelta

    svc = services(session, get_settings())
    identity = _identity(data)
    try:
        await svc["admin"].create_discount(
            identity,
            kind=__import__("app.core.enums", fromlist=["DiscountKind"]).DiscountKind.PERCENT,
            percent=__import__("decimal").Decimal(str(percent)),
            code_value=code_value,
            usage_limit=usage_limit,
            expires_at=datetime.now(UTC) + timedelta(days=expiry_days),
        )
    except StarinoError as exc:
        await message.answer(exc.user_message)
        await state.clear()
        return
    await state.clear()
    await message.answer("✓ کد تخفیف ایجاد شد.")


@router.callback_query(AdminCB.filter(F.action == "discount_deactivate"))
async def admin_discount_deactivate(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    await svc["admin"].deactivate_discount(identity, callback_data.id)
    await callback.answer("کد غیرفعال شد", show_alert=True)


# ---------------- Suppliers
@router.callback_query(AdminCB.filter(F.action == "suppliers"))
async def admin_suppliers(callback: CallbackQuery, data, session) -> None:
    if not await _guard(callback, data):
        return
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    from app.repositories.catalog_repository import CatalogRepository

    suppliers = await CatalogRepository(session).suppliers(active_only=False)
    buttons = []
    for s in suppliers:
        buttons.append([InlineKeyboardButton(text=f"{'✓' if s.is_active else '✕'} {s.code} | {s.adapter_type.value}", callback_data=AdminCB(action="supplier", id=s.id).pack())])
    buttons.append([InlineKeyboardButton(text="➕ تأمین‌کننده جدید", callback_data=AdminCB(action="supplier_create").pack())])
    buttons.append([InlineKeyboardButton(text="← پنل", callback_data=AdminCB(action="menu").pack())])
    await callback.message.edit_text(f"تأمین‌کنندگان: {len(suppliers)}", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "supplier"))
async def admin_supplier_detail(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    from app.repositories.catalog_repository import CatalogRepository

    supplier = await CatalogRepository(session).get_supplier(callback_data.id)
    if supplier is None:
        await callback.answer("پیدا نشد", show_alert=True)
        return
    buttons = [
        [InlineKeyboardButton(text="فعال/غیرفعال", callback_data=AdminCB(action="supplier_toggle", id=supplier.id).pack())],
        [InlineKeyboardButton(text="← تأمین‌کنندگان", callback_data=AdminCB(action="suppliers").pack())],
    ]
    text = (
        f"تأمین‌کننده {supplier.code}\n"
        f"نام: {supplier.name}\n"
        f"نوع: {supplier.adapter_type.value if hasattr(supplier.adapter_type, 'value') else supplier.adapter_type}\n"
        f"فعال: {supplier.is_active}\n"
        f"پیکربندی: {supplier.config}\n"
    )
    await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "supplier_toggle"))
async def admin_supplier_toggle(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    await svc["admin"].toggle_supplier(identity, callback_data.id)
    await callback.answer("وضعیت تغییر کرد", show_alert=True)


# ---------------- Membership settings
@router.callback_query(AdminCB.filter(F.action == "membership_settings"))
async def admin_membership_settings(callback: CallbackQuery, data, session) -> None:
    if not await _guard(callback, data):
        return
    from app.services.membership_service import MembershipService

    ms = MembershipService(callback.bot, session)
    enabled = await ms.is_enabled()
    group_id = await ms.group_id() or "—"
    username = await ms._setting("required_group_username", "required_group_username") or "—"
    invite = await ms._setting("required_group_invite_url", "required_group_invite_url") or "—"
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    buttons = [
        [InlineKeyboardButton(text=f"عضویت اجباری: {'روشن' if enabled else 'خاموش'}", callback_data=AdminCB(action="membership_toggle").pack())],
        [InlineKeyboardButton(text="ویرایش Group ID", callback_data=AdminCB(action="membership_edit_group").pack())],
        [InlineKeyboardButton(text="ویرایش Username", callback_data=AdminCB(action="membership_edit_username").pack())],
        [InlineKeyboardButton(text="ویرایش Invite URL", callback_data=AdminCB(action="membership_edit_invite").pack())],
        [InlineKeyboardButton(text="بررسی دسترسی ربات", callback_data=AdminCB(action="membership_check_access").pack())],
        [InlineKeyboardButton(text="← پنل", callback_data=AdminCB(action="menu").pack())],
    ]
    text = (
        "━━━━━━━━━━━━━━━━━━━━\n"
        "MEMBERSHIP · STARINO\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"وضعیت: {'روشن' if enabled else 'خاموش'}\n"
        f"Group ID: {group_id}\n"
        f"Username: {username}\n"
        f"Invite URL: {invite}\n\n"
        "وقتی این قابلیت روشن باشد، کاربران تا زمان عضویت در گروه رسمی STARINO اجازه استفاده از ربات را ندارند."
    )
    await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "membership_toggle"))
async def admin_membership_toggle(callback: CallbackQuery, data, session) -> None:
    if not await _guard(callback, data):
        return
    from app.services.membership_service import MembershipService

    ms = MembershipService(callback.bot, session)
    enabled = await ms.is_enabled()
    new_value = "false" if enabled else "true"
    # require group id when enabling
    if new_value == "true":
        gid = await ms.group_id()
        if gid is None:
            await callback.answer("ابتدا Group ID را تنظیم کنید", show_alert=True)
            return
    svc = services(session, get_settings())
    identity = _identity(data)
    await svc["settings"].set("membership_check_enabled", new_value, admin_id=identity.admin_id)
    # verify runtime
    ms2 = MembershipService(callback.bot, session)
    actual = await ms2.is_enabled()
    await callback.answer(f"عضویت اجباری {'روشن' if actual else 'خاموش'} شد", show_alert=True)
    await admin_membership_settings(callback, data, session)


@router.callback_query(AdminCB.filter(F.action == "membership_edit_group"))
async def admin_membership_edit_group(callback: CallbackQuery, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.setting_value)
    await state.update_data(setting_key="required_group_id")
    await callback.message.answer("Group ID عددی را ارسال کنید (مثال: -1005762471894):")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "membership_edit_username"))
async def admin_membership_edit_username(callback: CallbackQuery, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.setting_value)
    await state.update_data(setting_key="required_group_username")
    await callback.message.answer("Username گروه را ارسال کنید (با یا بدون @):")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "membership_edit_invite"))
async def admin_membership_edit_invite(callback: CallbackQuery, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.setting_value)
    await state.update_data(setting_key="required_group_invite_url")
    await callback.message.answer("لینک ورود به گروه را ارسال کنید:")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "membership_check_access"))
async def admin_membership_check_access(callback: CallbackQuery, data, session) -> None:
    if not await _guard(callback, data):
        return
    from app.services.membership_service import MembershipService

    ms = MembershipService(callback.bot, session)
    group_id = await ms.group_id()
    if group_id is None:
        await callback.answer("Group ID تنظیم نشده است", show_alert=True)
        return
    try:
        member = await callback.bot.get_chat_member(group_id, callback.bot.id)
        status = getattr(member, "status", "unknown")
    except Exception as exc:
        await callback.answer(f"خطا: {exc}", show_alert=True)
        return
    await callback.answer(f"وضعیت ربات در گروه: {status}", show_alert=True)


# ---------------- Report settings
@router.callback_query(AdminCB.filter(F.action == "report_settings"))
async def admin_report_settings(callback: CallbackQuery, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    purchase = await svc["settings"].get("purchase_report_enabled", "false")
    ton = await svc["settings"].get("ton_report_enabled", "false")
    chat_id = await svc["settings"].get("report_chat_id", "")
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    buttons = [
        [InlineKeyboardButton(text=f"گزارش خرید: {'روشن' if purchase == 'true' else 'خاموش'}", callback_data=AdminCB(action="report_toggle", value="purchase").pack())],
        [InlineKeyboardButton(text=f"گزارش TON: {'روشن' if ton == 'true' else 'خاموش'}", callback_data=AdminCB(action="report_toggle", value="ton").pack())],
        [InlineKeyboardButton(text="ویرایش Report Chat ID", callback_data=AdminCB(action="report_edit_chat").pack())],
        [InlineKeyboardButton(text="← پنل", callback_data=AdminCB(action="menu").pack())],
    ]
    text = (
        "━━━━━━━━━━━━━━━━━━━━\n"
        "REPORTS · STARINO\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"گزارش خرید: {'روشن' if purchase == 'true' else 'خاموش'}\n"
        f"گزارش TON: {'روشن' if ton == 'true' else 'خاموش'}\n"
        f"Report Chat ID: {chat_id or '—'}\n\n"
        "گزارش TON مستقل از خرید است و هرگز به‌عنوان خرید موفق محصول نمایش داده نمی‌شود."
    )
    await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "report_toggle"))
async def admin_report_toggle(callback: CallbackQuery, callback_data: AdminCB, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    key = "purchase_report_enabled" if callback_data.value == "purchase" else "ton_report_enabled"
    current = await svc["settings"].get(key, "false")
    new_value = "false" if current == "true" else "true"
    await svc["settings"].set(key, new_value, admin_id=identity.admin_id)
    await callback.answer(f"گزارش {'روشن' if new_value == 'true' else 'خاموش'} شد", show_alert=True)
    await admin_report_settings(callback, data, session)


@router.callback_query(AdminCB.filter(F.action == "report_edit_chat"))
async def admin_report_edit_chat(callback: CallbackQuery, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.setting_value)
    await state.update_data(setting_key="report_chat_id")
    await callback.message.answer("Report Chat ID را ارسال کنید (مثال: -1005762471894):")
    await callback.answer()


# ---------------- Settings
@router.callback_query(AdminCB.filter(F.action == "settings"))
async def admin_settings(callback: CallbackQuery, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    settings_list = await svc["settings"].all()
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    buttons = []
    for s in settings_list[:40]:
        buttons.append([InlineKeyboardButton(text=s.key, callback_data=AdminCB(action="setting_edit", value=s.key).pack())])
    buttons.append([InlineKeyboardButton(text="← پنل", callback_data=AdminCB(action="menu").pack())])
    await callback.message.edit_text("تنظیمات", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "setting_edit"))
async def admin_setting_edit_prompt(callback: CallbackQuery, callback_data: AdminCB, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.setting_value)
    await state.update_data(setting_key=callback_data.value)
    await callback.message.answer(f"مقدار جدید برای {callback_data.value} را ارسال کنید:")
    await callback.answer()


@router.message(AdminStates.setting_value)
async def admin_setting_value_text(message: Message, state: FSMContext, session, data) -> None:
    if not await _guard(message, data):
        return
    state_data = await state.get_data()
    key = state_data.get("setting_key")
    value = (message.text or "").strip()
    svc = services(session, get_settings())
    identity = _identity(data)
    if state_data.get("referral_level_id"):
        parts = [p.strip() for p in (message.text or "").split(",")]
        if len(parts) < 3:
            await message.answer("فرمت: min,max,percent")
            return
        try:
            min_volume = int(parts[0])
            max_volume = int(parts[1]) if parts[1] else None
            percent = __import__("decimal").Decimal(parts[2])
        except ValueError:
            await message.answer("مقادیر نامعتبر هستند.")
            return
        try:
            await svc["referrals"].update_level(state_data["referral_level_id"], min_volume=min_volume, max_volume=max_volume, commission_percent=percent)
        except StarinoError as exc:
            await message.answer(exc.user_message)
            await state.clear()
            return
        await state.clear()
        await message.answer("✓ سطح معرفی به‌روزرسانی شد.")
        return
    # Validation for sensitive group/report settings
    if key in {"required_group_id", "report_chat_id"}:
        try:
            int(value)
        except ValueError:
            await message.answer("شناسه باید عدد صحیح باشد.")
            return
    if key == "required_group_username":
        value = value.lstrip("@")
    if key == "required_group_invite_url" and value and not value.startswith(("https://t.me/", "https://telegram.me/")):
        await message.answer("لینک گروه معتبر نیست.")
        return
    try:
        await svc["settings"].set(key, value, admin_id=identity.admin_id)
    except StarinoError as exc:
        await message.answer(exc.user_message)
        await state.clear()
        return
    await state.clear()
    await message.answer("✓ تنظیم ذخیره شد.")


# ---------------- Admins
@router.callback_query(AdminCB.filter(F.action == "admins"))
async def admin_admins(callback: CallbackQuery, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    admins = await svc["admin"].list_admins()
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    buttons = []
    for admin in admins:
        buttons.append([InlineKeyboardButton(text=f"{admin.telegram_id} | {admin.role.value}", callback_data=AdminCB(action="admin", id=admin.id).pack())])
    buttons.append([InlineKeyboardButton(text="➕ افزودن مدیر", callback_data=AdminCB(action="admin_add").pack())])
    buttons.append([InlineKeyboardButton(text="← پنل", callback_data=AdminCB(action="menu").pack())])
    await callback.message.edit_text(f"مدیران: {len(admins)}", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await callback.answer()


@router.callback_query(AdminCB.filter(F.action == "admin_add"))
async def admin_admin_add_prompt(callback: CallbackQuery, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.admin_add_id)
    await callback.message.answer("شناسه تلگرام مدیر جدید را ارسال کنید:")
    await callback.answer()


@router.message(AdminStates.admin_add_id)
async def admin_admin_add_id(message: Message, state: FSMContext) -> None:
    try:
        telegram_id = int((message.text or "").strip())
    except ValueError:
        await message.answer("شناسه نامعتبر است.")
        return
    await state.update_data(admin_telegram_id=telegram_id)
    await state.set_state(AdminStates.admin_add_role)
    await message.answer("نقش را ارسال کنید: superadmin / admin / support")


@router.message(AdminStates.admin_add_role)
async def admin_admin_add_role(message: Message, state: FSMContext, session, data) -> None:
    if not await _guard(message, data):
        return
    role_text = (message.text or "").strip().lower()
    try:
        role = AdminRole(role_text)
    except ValueError:
        await message.answer("نقش نامعتبر است.")
        return
    state_data = await state.get_data()
    svc = services(session, get_settings())
    identity = _identity(data)
    try:
        await svc["admin"].add_admin(identity, telegram_id=state_data["admin_telegram_id"], role=role)
    except StarinoError as exc:
        await message.answer(exc.user_message)
        await state.clear()
        return
    await state.clear()
    await message.answer("✓ مدیر اضافه شد.")


# ---------------- Reports
@router.callback_query(AdminCB.filter(F.action == "reports"))
async def admin_reports(callback: CallbackQuery, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    report = await svc["admin"].reports(identity, period_days=30)
    products = await svc["admin"].revenue_by_product(identity, limit=8)
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    lines = [
        "━━━━━━━━━━━━━━━━━━━━",
        "REPORTS · 30 DAYS",
        "━━━━━━━━━━━━━━━━━━━━",
        "",
        f"سفارش‌ها: {report['total_orders']}",
        f"تکمیل: {report['completed_orders']}",
        f"فروش: {report['sales']:,} تومان",
        f"سود: {report['profit']:,} تومان",
        f"کاربران جدید: {report['new_users']}",
        f"پرداخت تأییدشده: {report['verified_payments']:,} تومان",
        "",
        "پرفروش‌ترین محصولات:",
    ]
    for name, count, total in products:
        lines.append(f"• {name}: {count} سفارش | {total:,} تومان")
    await callback.message.edit_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="← پنل", callback_data=AdminCB(action="menu").pack())]]), parse_mode="HTML")
    await callback.answer()


# ---------------- Product create flow
@router.callback_query(AdminCB.filter(F.action == "product_create"))
async def admin_product_create_prompt(callback: CallbackQuery, callback_data: AdminCB, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.product_name)
    await state.update_data(product_category_id=callback_data.id)
    await callback.message.answer("نام محصول را ارسال کنید:")
    await callback.answer()


@router.message(AdminStates.product_name)
async def admin_product_name_text(message: Message, state: FSMContext) -> None:
    await state.update_data(product_name=(message.text or "").strip())
    await state.set_state(AdminStates.product_price)
    await message.answer("قیمت و هزینه را به صورت `قیمت,هزینه` ارسال کنید:")


@router.message(AdminStates.product_price)
async def admin_product_price_create_text(message: Message, state: FSMContext) -> None:
    parts = (message.text or "").replace(" ", "").split(",")
    try:
        price = int(parts[0])
        cost = int(parts[1]) if len(parts) > 1 else 0
    except ValueError:
        await message.answer("فرمت نامعتبر است.")
        return
    await state.update_data(product_price=price, product_cost=cost)
    await state.set_state(AdminStates.product_min)
    await message.answer("حداقل و حداکثر تعداد را به صورت `min,max` ارسال کنید:")


@router.message(AdminStates.product_min)
async def admin_product_min_create_text(message: Message, state: FSMContext) -> None:
    parts = (message.text or "").replace(" ", "").split(",")
    try:
        min_q = int(parts[0])
        max_q = int(parts[1]) if len(parts) > 1 else min_q
    except ValueError:
        await message.answer("فرمت نامعتبر است.")
        return
    await state.update_data(product_min=min_q, product_max=max_q)
    await state.set_state(AdminStates.product_destination)
    await message.answer("نوع مقصد و برچسب را به صورت `kind,label` ارسال کنید. مثال: telegram_username,نام کاربری")


@router.message(AdminStates.product_destination)
async def admin_product_destination_create_text(message: Message, state: FSMContext) -> None:
    parts = (message.text or "").split(",", 1)
    kind = parts[0].strip()
    label = parts[1].strip() if len(parts) > 1 else "مقصد"
    await state.update_data(product_destination_kind=kind, product_destination_label=label)
    await state.set_state(AdminStates.product_supplier)
    await message.answer("شناسه تأمین‌کننده و حالت تحویل را به صورت `supplier_id,auto/manual` ارسال کنید. مثال: 0,manual")


@router.message(AdminStates.product_supplier)
async def admin_product_supplier_create_text(message: Message, state: FSMContext, session, data) -> None:
    if not await _guard(message, data):
        return
    parts = (message.text or "").replace(" ", "").split(",")
    supplier_id = int(parts[0]) if parts and parts[0].isdigit() else None
    if supplier_id == 0:
        supplier_id = None
    delivery_mode = parts[1] if len(parts) > 1 else "manual"
    state_data = await state.get_data()
    svc = services(session, get_settings())
    identity = _identity(data)
    from app.core.enums import DeliveryMode, DestinationKind

    try:
        await svc["admin"].create_product(
            identity,
            category_id=state_data["product_category_id"],
            name_fa=state_data["product_name"],
            price=state_data["product_price"],
            cost_price=state_data["product_cost"],
            min_quantity=state_data["product_min"],
            max_quantity=state_data["product_max"],
            destination_kind=DestinationKind(state_data["product_destination_kind"]),
            destination_label_fa=state_data["product_destination_label"],
            delivery_mode=DeliveryMode(delivery_mode),
            supplier_id=supplier_id,
            is_active=True,
        )
    except (StarinoError, ValueError) as exc:
        await message.answer(getattr(exc, "user_message", str(exc)))
        await state.clear()
        return
    await state.clear()
    await message.answer("✓ محصول ایجاد شد.")

# ---------------- Suppliers create (simple)
@router.callback_query(AdminCB.filter(F.action == "supplier_create"))
async def admin_supplier_create_prompt(callback: CallbackQuery, state: FSMContext, data) -> None:
    if not await _guard(callback, data):
        return
    await state.set_state(AdminStates.supplier_name)
    await callback.message.answer("نام تأمین‌کننده را ارسال کنید:")
    await callback.answer()


@router.message(AdminStates.supplier_name)
async def admin_supplier_name_text(message: Message, state: FSMContext) -> None:
    await state.update_data(supplier_name=(message.text or "").strip())
    await state.set_state(AdminStates.supplier_code)
    await message.answer("کد تأمین‌کننده (انگلیسی کوچک) را ارسال کنید:")


@router.message(AdminStates.supplier_code)
async def admin_supplier_code_text(message: Message, state: FSMContext, session, data) -> None:
    if not await _guard(message, data):
        return
    state_data = await state.get_data()
    from app.utils.validators import validate_supplier_code

    try:
        code = validate_supplier_code(message.text or "")
    except Exception as exc:
        await message.answer(str(getattr(exc, "user_message", "کد نامعتبر است.")))
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    try:
        await svc["admin"].create_supplier(identity, code=code, name=state_data["supplier_name"], adapter_type=__import__("app.core.enums", fromlist=["SupplierAdapterType"]).SupplierAdapterType.MANUAL, is_active=True, config={})
    except StarinoError as exc:
        await message.answer(exc.user_message)
        await state.clear()
        return
    await state.clear()
    await message.answer("✓ تأمین‌کننده ایجاد شد.")


# ---------------- TON diagnostics
@router.callback_query(AdminCB.filter(F.action == "ton_status"))
async def admin_ton_status(callback: CallbackQuery, data, session) -> None:
    if not await _guard(callback, data):
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    status = await svc["admin"].ton_status(identity)
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    text = (
        "━━━━━━━━━━━━━━━━━━━━\n"
        "TON CENTER · STARINO\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"پیکربندی: {'فعال' if status['configured'] else 'غیرفعال'}\n"
        f"مانیتور: {'فعال' if status['monitor_enabled'] else 'غیرفعال'}\n"
        f"شبکه: {status['network']}\n"
        f"API URL: {status['api_url']}\n"
        f"کیف پول مقصد: {status['destination_masked']}\n"
        f"اتصال: {'OK' if status['connectivity'] else 'FAILED'}\n"
        f"تراکنش‌های رصدشده: {status['monitored_transactions']}\n"
        f"آخرین همگام‌سازی: {status['last_success_at']}\n"
        f"آخرین خطا: {status['last_error'] or '—'}\n"
    )
    await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="← پنل", callback_data=AdminCB(action="menu").pack())]]), parse_mode="HTML")
    await callback.answer()


# ---------------- Message state handlers for order refund reason (shared)
@router.message(AdminStates.order_refund_reason)
async def admin_order_refund_reason_text(message: Message, state: FSMContext, session, data) -> None:
    if not await _guard(message, data):
        return
    state_data = await state.get_data()
    reason = (message.text or "").strip()
    if len(reason) < 3:
        await message.answer("دلیل باید حداقل ۳ کاراکتر باشد.")
        return
    svc = services(session, get_settings())
    identity = _identity(data)
    if state_data.get("reject_payment_id"):
        try:
            await svc["admin"].reject_payment(identity, state_data["reject_payment_id"], reason)
        except StarinoError as exc:
            await message.answer(exc.user_message)
            await state.clear()
            return
        await state.clear()
        await message.answer("✓ پرداخت رد شد.")
        return
    order_id = state_data.get("refund_order_id")
    if order_id:
        try:
            await svc["admin"].refund_order(identity, order_id, reason)
        except StarinoError as exc:
            await message.answer(exc.user_message)
            await state.clear()
            return
        await state.clear()
        await message.answer("✓ بازگشت وجه انجام شد.")
        return
    await state.clear()


# ---------------- Reports menu entry
@router.callback_query(AdminCB.filter(F.action == "reports"))
async def admin_reports_menu(callback: CallbackQuery, data, session) -> None:
    if not await _guard(callback, data):
        return
    await admin_reports(callback, data, session)


# ---------------- Settings value handler already above
# ---------------- Ensure setting_value state handled
# ---------------- Navigation back for user_search etc handled by state
