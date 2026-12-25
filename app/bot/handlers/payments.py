from __future__ import annotations

import html

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot.callbacks import OrderCB, PayCB
from app.bot.keyboards.wallet import topup_method_keyboard
from app.bot.states import WalletStates
from app.bot.utils import services
from app.config import get_settings
from app.core.exceptions import StarinoError
from app.utils.money import parse_toman

router = Router(name="payments")


async def _create_order_from_state(session, user, data) -> object:
    svc = services(session, get_settings())
    order = await svc["orders"].create_order(
        user_id=user.id,
        product_id=data["product_id"],
        quantity=data["quantity"],
        destination=data["destination"],
        destination_note=data.get("destination_note"),
        discount_code=data.get("discount_code"),
        use_store_credit=False,
        expected_total=data.get("expected_total"),
    )
    return order


async def handle_paywallet(callback: CallbackQuery, callback_data: OrderCB, state: FSMContext, session) -> None:
    data = await state.get_data()
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(callback.from_user.id)
    order_id = callback_data.order_id or data.get("order_id")
    if order_id is None:
        order = await _create_order_from_state(session, user, data)
        order_id = order.id
        await state.update_data(order_id=order_id)
    try:
        order = await svc["orders"].pay_with_wallet(order_id, user_id=user.id, method=__import__("app.core.enums", fromlist=["PaymentMethod"]).PaymentMethod.WALLET)
    except StarinoError as exc:
        await callback.answer(exc.user_message, show_alert=True)
        return
    await state.clear()
    await callback.message.answer(
        "━━━━━━━━━━━━━━━━━━━━\n"
        "PAYMENT COMPLETE\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"✓ پرداخت از کیف پول با موفقیت انجام شد.\n"
        f"کد پیگیری: <code>{order.tracking_code}</code>",
        parse_mode="HTML",
    )
    from app.services.delivery_service import DeliveryService

    outcome = await DeliveryService(session, get_settings()).submit(order.id)
    await callback.message.answer(f"وضعیت تحویل: {outcome.state.value}")
    await callback.answer()


@router.callback_query(PayCB.filter(F.action == "method"))
async def payment_method_selected(callback: CallbackQuery, callback_data: PayCB, state: FSMContext, session) -> None:
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(callback.from_user.id)
    data = await state.get_data()
    order_id = callback_data.order_id or data.get("order_id")
    if order_id is None:
        try:
            order = await _create_order_from_state(session, user, data)
            order_id = order.id
            await state.update_data(order_id=order_id)
        except StarinoError as exc:
            await callback.answer(exc.user_message, show_alert=True)
            return
    method_str = callback_data.method
    PaymentMethod = __import__("app.core.enums", fromlist=["PaymentMethod"]).PaymentMethod
    method_enum = {
        "online": PaymentMethod.ONLINE_GATEWAY,
        "crypto": PaymentMethod.CRYPTO,
        "manual": PaymentMethod.MANUAL_RIAL,
        "ton": PaymentMethod.TON,
        "stars": PaymentMethod.STARS,
        "tron": PaymentMethod.TRON,
    }.get(method_str)
    if method_enum is None:
        await callback.answer("روش نامعتبر", show_alert=True)
        return
    # Server-side eligibility enforcement
    from app.repositories.catalog_repository import CatalogRepository
    from app.services.payment_eligibility_service import PaymentEligibilityService

    product_id = data.get("product_id")
    if product_id is not None and order_id is None:
        product = await CatalogRepository(session).get_product(product_id)
        if product is not None:
            methods = await svc["payments"].available_methods()
            if not PaymentEligibilityService.is_allowed(product.product_type, "telegram_bot", method_enum, methods):
                await callback.answer("این روش پرداخت برای این محصول مجاز نیست.", show_alert=True)
                return
    if method_enum == PaymentMethod.TON:
        try:
            payment, instructions, _ = await svc["payments"].start_ton_payment(user_id=user.id, amount=data.get("quote_total", 0) or 0)
        except StarinoError as exc:
            await callback.answer(exc.user_message, show_alert=True)
            return
        await state.clear()
        await callback.message.answer("💎 پرداخت TON\n\n" + instructions, parse_mode="HTML")
        await callback.answer()
        return

    if method_enum == PaymentMethod.STARS:
        try:
            payment, stars_amount = await svc["payments"].start_stars_payment(user_id=user.id, amount=data.get("quote_total", 0) or 0, order_id=order_id)
        except StarinoError as exc:
            await callback.answer(exc.user_message, show_alert=True)
            return
        await state.clear()
        await callback.bot.send_invoice(
            chat_id=callback.from_user.id,
            title="پرداخت سفارش STARINO",
            description=f"سفارش {order_id} به مبلغ {data.get('quote_total',0):,} تومان",
            payload=f"stars:{payment.id}",
            currency="XTR",
            prices=[{"label": "Stars", "amount": stars_amount}],
        )
        await callback.answer()
        return

    if method_enum == PaymentMethod.MANUAL_RIAL:
        await state.set_state(WalletStates.receipt)
        await state.update_data(order_id=order_id, manual_order=True)
        from app.services.settings_service import SettingsService

        card_number = await SettingsService(session).get("manual_card_number")
        holder = await SettingsService(session).get("manual_card_holder")
        bank = await SettingsService(session).get("manual_bank_name")
        instructions = await SettingsService(session).get("manual_payment_instructions")
        order = await svc["orders"].get_for_user(order_id, user.id)
        await callback.message.answer(
            "🧾 پرداخت کارت‌به‌کارت\n\n"
            f"شماره کارت: <code>{html.escape(card_number or '—')}</code>\n"
            f"نام صاحب کارت: {html.escape(holder or '—')}\n"
            f"بانک: {html.escape(bank or '—')}\n\n"
            f"مبلغ: {order.total_amount:,} تومان\n\n"
            f"{html.escape(instructions)}\n\n"
            "پس از واریز، تصویر رسید را در همین ربات ارسال کنید.",
            parse_mode="HTML",
        )
        await callback.answer()
        return
    # online/crypto
    try:
        result = await svc["payments"].start_online(
            user_id=user.id, method=method_enum, order_id=order_id
        )
    except StarinoError as exc:
        await callback.answer(exc.user_message, show_alert=True)
        return
    await state.clear()
    if method_enum.value == "online_gateway":
        await callback.message.answer(
            f"🏦 پرداخت آنلاین\n\nبرای پرداخت روی لینک زیر بزنید:\n{result.payment_url}\n\n"
            "پس از پرداخت، وضعیت به‌صورت خودکار بررسی می‌شود.",
            parse_mode="HTML",
        )
    else:
        await callback.message.answer(
            f"₿ پرداخت رمزارزی\n\nبرای پرداخت روی لینک زیر بزنید:\n{result.payment_url}\n\n"
            "پس از تأیید ارائه‌دهنده، موجودی شما به‌روزرسانی می‌شود.",
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(PayCB.filter(F.action == "topup"))
async def topup_start(callback: CallbackQuery, callback_data: PayCB, state: FSMContext, session) -> None:
    method = callback_data.method
    if not method:
        await state.clear()
        await state.set_state(WalletStates.amount)
        await state.update_data(topup_purpose="wallet")
        await callback.message.answer("➕ مبلغ افزایش موجودی (به تومان) را وارد کنید:")
        await callback.answer()
        return
    await callback.answer()


@router.message(WalletStates.amount)
async def topup_amount_text(message: Message, state: FSMContext, session) -> None:
    try:
        amount = parse_toman(message.text or "")
    except Exception as exc:
        await message.answer(str(getattr(exc, "user_message", "مبلغ نامعتبر است.")))
        return
    await state.update_data(amount=amount, awaiting_method=True)
    from app.bot.utils import services

    svc = services(session, get_settings())
    methods = await svc["payments"].available_methods()
    await message.answer("روش پرداخت را انتخاب کنید:", reply_markup=topup_method_keyboard(methods))


@router.callback_query(PayCB.filter((F.action == "topup") & (F.method != "")))
async def topup_method_selected(callback: CallbackQuery, callback_data: PayCB, state: FSMContext, session) -> None:
    data = await state.get_data()
    amount = data.get("amount")
    if not amount:
        await callback.answer("ابتدا مبلغ را وارد کنید", show_alert=True)
        return
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(callback.from_user.id)
    method_str = callback_data.method
    PaymentMethod = __import__("app.core.enums", fromlist=["PaymentMethod"]).PaymentMethod
    method_enum = {
        "online": PaymentMethod.ONLINE_GATEWAY,
        "crypto": PaymentMethod.CRYPTO,
        "manual": PaymentMethod.MANUAL_RIAL,
        "ton": PaymentMethod.TON,
        "stars": PaymentMethod.STARS,
        "tron": PaymentMethod.TRON,
    }.get(method_str)
    if method_enum is None:
        await callback.answer("روش نامعتبر", show_alert=True)
        return

    if method_enum == PaymentMethod.TON:
        try:
            payment, instructions, _ = await svc["payments"].start_ton_payment(user_id=user.id, amount=amount)
        except StarinoError as exc:
            await callback.answer(exc.user_message, show_alert=True)
            return
        await state.clear()
        await callback.message.answer("💎 پرداخت TON\n\n" + instructions, parse_mode="HTML")
        await callback.answer()
        return

    if method_enum == PaymentMethod.STARS:
        try:
            payment, stars_amount = await svc["payments"].start_stars_payment(user_id=user.id, amount=amount)
        except StarinoError as exc:
            await callback.answer(exc.user_message, show_alert=True)
            return
        await state.clear()
        await callback.bot.send_invoice(
            chat_id=callback.from_user.id,
            title="افزایش موجودی STARINO",
            description=f"شارژ کیف پول به مبلغ {amount:,} تومان",
            payload=f"stars:{payment.id}",
            currency="XTR",
            prices=[{"label": "Stars", "amount": stars_amount}],
        )
        await callback.answer()
        return

    if method_enum == PaymentMethod.TRON:
        try:
            payment, instructions, _ = await svc["payments"].start_tron_payment(user_id=user.id, amount=amount)
        except StarinoError as exc:
            await callback.answer(exc.user_message, show_alert=True)
            return
        await state.clear()
        await callback.message.answer("⚡ پرداخت TRON\n\n" + instructions, parse_mode="HTML")
        await callback.answer()
        return

    if method_enum == PaymentMethod.MANUAL_RIAL:
        await state.set_state(WalletStates.receipt)
        await state.update_data(manual_topup=True, amount=amount)
        from app.services.settings_service import SettingsService

        card_number = await SettingsService(session).get("manual_card_number")
        holder = await SettingsService(session).get("manual_card_holder")
        bank = await SettingsService(session).get("manual_bank_name")
        instructions = await SettingsService(session).get("manual_payment_instructions")
        await callback.message.answer(
            "🧾 پرداخت کارت‌به‌کارت\n\n"
            f"شماره کارت: <code>{html.escape(card_number or '—')}</code>\n"
            f"نام صاحب کارت: {html.escape(holder or '—')}\n"
            f"بانک: {html.escape(bank or '—')}\n\n"
            f"مبلغ: {amount:,} تومان\n\n"
            f"{html.escape(instructions)}\n\n"
            "پس از واریز، تصویر رسید را ارسال کنید.",
            parse_mode="HTML",
        )
        await callback.answer()
        return
    try:
        result = await svc["payments"].start_online(user_id=user.id, method=method_enum, amount=amount)
    except StarinoError as exc:
        await callback.answer(exc.user_message, show_alert=True)
        return
    await state.clear()
    await callback.message.answer(f"لینک پرداخت:\n{result.payment_url}", parse_mode="HTML")
    await callback.answer()


@router.message(WalletStates.receipt, F.photo | F.document)
async def receipt_upload(message: Message, state: FSMContext, session) -> None:
    data = await state.get_data()
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(message.from_user.id)
    if message.photo:
        file_id = message.photo[-1].file_id
        file_type = "photo"
    else:
        file_id = message.document.file_id
        file_type = "document"
    try:
        if data.get("manual_order"):
            payment = await svc["payments"].create_manual_receipt(
                user_id=user.id,
                amount=None,
                order_id=data.get("order_id"),
                receipt_file_id=file_id,
                receipt_file_type=file_type,
                payer_note=message.caption,
            )
        else:
            payment = await svc["payments"].create_manual_receipt(
                user_id=user.id,
                amount=data.get("amount"),
                order_id=None,
                receipt_file_id=file_id,
                receipt_file_type=file_type,
                payer_note=message.caption,
            )
    except StarinoError as exc:
        await message.answer(exc.user_message)
        return
    await state.clear()
    await message.answer(
        f"✅ رسید شما ثبت شد و در انتظار بررسی مدیر است.\nشناسه پرداخت: <code>{payment.public_id}</code>",
        parse_mode="HTML",
    )
    await notify_admins_new_payment(message.bot, payment.id)


async def notify_admins_new_payment(bot, payment_id: int) -> None:
    from app.bot.utils import services as _services
    from app.config import get_settings
    from app.core.database import Database

    settings = get_settings()
    database = Database(settings)
    async with database.session() as session:
        svc = _services(session, settings)
        payment = await svc["payments"].get_for_admin(payment_id)
        text = (
            f"💳 رسید جدید برای بررسی\n"
            f"کاربر: {payment.user_id}\n"
            f"مبلغ: {payment.amount:,} تومان\n"
            f"پرداخت: {payment.id}"
        )
        recipients = set(settings.admin_ids)
        if settings.admin_log_chat_id:
            recipients.add(settings.admin_log_chat_id)
        for rid in recipients:
            try:
                await bot.send_message(rid, text, parse_mode="HTML")
            except Exception:
                pass
    await database.dispose()


@router.callback_query(PayCB.filter(F.action == "transactions"))
async def transactions_list(callback: CallbackQuery, session) -> None:
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(callback.from_user.id)
    rows, total = await svc["wallet"].history(user.id, page=0, per_page=8)
    lines = ["📜 تراکنش‌های اخیر\n"]
    for tx in rows:
        sign = "+" if tx.direction.value == "credit" else "-"
        lines.append(f"{sign}{tx.amount:,} | {tx.transaction_type.value} | {tx.created_at.strftime('%Y-%m-%d')}")
    await callback.message.edit_text("\n".join(lines) if rows else "تراکنشی ندارید.", parse_mode="HTML")
    await callback.answer()


@router.pre_checkout_query()
async def stars_pre_checkout(pre_checkout_query, session) -> None:
    payload = pre_checkout_query.invoice_payload or ""
    if not payload.startswith("stars:"):
        await pre_checkout_query.answer(ok=False, error_message="پرداخت نامعتبر است.")
        return
    try:
        payment_id = int(payload.split(":", 1)[1])
    except (ValueError, IndexError):
        await pre_checkout_query.answer(ok=False, error_message="پرداخت نامعتبر است.")
        return
    svc = services(session, get_settings())
    try:
        payment = await svc["payments"].get_for_admin(payment_id)
    except Exception:
        await pre_checkout_query.answer(ok=False, error_message="پرداخت پیدا نشد.")
        return
    if payment.status.value != "pending":
        await pre_checkout_query.answer(ok=False, error_message="این پرداخت قابل پرداخت نیست.")
        return
    expected_stars = int((payment.provider_payload or {}).get("expected_stars", 0))
    if expected_stars > 0 and pre_checkout_query.total_amount != expected_stars:
        await pre_checkout_query.answer(ok=False, error_message="مبلغ پرداخت نامعتبر است.")
        return
    if pre_checkout_query.currency != "XTR":
        await pre_checkout_query.answer(ok=False, error_message="واحد پول نامعتبر است.")
        return
    await pre_checkout_query.answer(ok=True)


@router.message(F.successful_payment)
async def stars_successful_payment(message: Message, session) -> None:
    sp = message.successful_payment
    if sp is None or not (sp.invoice_payload or "").startswith("stars:"):
        return
    try:
        payment_id = int(sp.invoice_payload.split(":", 1)[1])
    except (ValueError, IndexError):
        await message.answer("پرداخت نامعتبر است.")
        return
    svc = services(session, get_settings())
    try:
        payment = await svc["payments"].handle_stars_payment(payment_id, sp.telegram_payment_charge_id, sp.total_amount)
    except StarinoError as exc:
        await message.answer(exc.user_message)
        return
    if payment.purpose.value == "order_settlement" and payment.order_id:
        await message.answer("✓ پرداخت سفارش با موفقیت انجام شد.", parse_mode="HTML")
        from app.services.delivery_service import DeliveryService

        outcome = await DeliveryService(session, get_settings()).submit(payment.order_id)
        await message.answer(f"وضعیت تحویل: {outcome.state.value}")
    else:
        await message.answer("✓ موجودی شما با Telegram Stars به‌روزرسانی شد.", parse_mode="HTML")
