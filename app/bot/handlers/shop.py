from __future__ import annotations

import html

from aiogram import Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot.callbacks import OrderCB, ShopCB
from app.bot.keyboards.shop import (
    categories_keyboard,
    product_detail_keyboard,
    products_keyboard,
    quantity_keyboard,
)
from app.bot.states import ShopStates
from app.bot.utils import services
from app.config import get_settings
from app.repositories.catalog_repository import CatalogRepository
from app.utils.validators import normalize_destination

router = Router(name="shop")


@router.callback_query(ShopCB.filter())
async def shop_callback(callback: CallbackQuery, callback_data: ShopCB, state: FSMContext, session) -> None:
    services(session, get_settings())
    action = callback_data.action
    if action == "back":
        await state.clear()
        cats = await CatalogRepository(session).categories(active_only=True)
        await callback.message.edit_text("🛍 <b>خرید محصول</b>", reply_markup=categories_keyboard(cats), parse_mode="HTML")
        await callback.answer()
        return
    if action == "cat":
        page = max(1, callback_data.page)
        per_page = 8
        products, total = await CatalogRepository(session).products(
            category_id=callback_data.category_id, active_only=True, offset=(page - 1) * per_page, limit=per_page
        )
        has_prev = page > 1
        has_next = page * per_page < total
        await callback.message.edit_text(
            "🛍 محصولات",
            reply_markup=products_keyboard(products, callback_data.category_id, page, has_prev, has_next),
            parse_mode="HTML",
        )
        await callback.answer()
        return
    if action == "prod":
        product = await CatalogRepository(session).get_product(callback_data.product_id)
        if product is None:
            await callback.answer("محصول پیدا نشد", show_alert=True)
            return
        from app.utils.enums import enum_value

        text = (
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"{html.escape(product.name_fa)}\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"{html.escape(product.description_fa or '')}\n\n"
            f"💰 قیمت: {product.price:,} تومان\n"
            f"📦 تعداد: {product.min_quantity}–{product.max_quantity}\n"
            f"📌 مقصد: {html.escape(product.destination_label_fa)}\n"
            f"🚚 تحویل: {'خودکار' if enum_value(product.delivery_mode) == 'auto' else 'دستی'}"
        )
        await callback.message.edit_text(
            text,
            reply_markup=product_detail_keyboard(product.id, product.category_id),
            parse_mode="HTML",
        )
        await callback.answer()
        return
    if action == "buy":
        product = await CatalogRepository(session).get_product(callback_data.product_id)
        if product is None:
            await callback.answer("محصول پیدا نشد", show_alert=True)
            return
        await state.clear()
        await state.update_data(product_id=product.id, category_id=product.category_id)
        if product.min_quantity == product.max_quantity:
            await state.update_data(quantity=product.min_quantity)
            await state.set_state(ShopStates.destination)
            await callback.message.answer(
                f"📌 {html.escape(product.destination_label_fa)}\n\n"
                f"{html.escape(product.destination_help_fa or 'مقدار را وارد کنید.')}",
                parse_mode="HTML",
            )
        else:
            await state.set_state(ShopStates.quantity)
            await callback.message.answer(
                "🔢 تعداد را انتخاب کنید:",
                reply_markup=quantity_keyboard(product.id, product.min_quantity, product.max_quantity),
                parse_mode="HTML",
            )
        await callback.answer()
        return
    if action == "qty":
        data = await state.get_data()
        product_id = callback_data.product_id or data.get("product_id")
        product = await CatalogRepository(session).get_product(product_id)
        if product is None:
            await callback.answer("محصول پیدا نشد", show_alert=True)
            return
        if callback_data.value == -1:
            await state.set_state(ShopStates.quantity)
            await callback.message.answer("تعداد مورد نظر را به صورت عدد وارد کنید:")
            await callback.answer()
            return
        await state.update_data(quantity=callback_data.value)
        await state.set_state(ShopStates.destination)
        await callback.message.answer(
            f"📌 {html.escape(product.destination_label_fa)}\n\n{html.escape(product.destination_help_fa or '')}",
            parse_mode="HTML",
        )
        await callback.answer()
        return
    await callback.answer()


@router.message(ShopStates.quantity)
async def shop_quantity_text(message: Message, state: FSMContext, session) -> None:
    data = await state.get_data()
    product = await CatalogRepository(session).get_product(data["product_id"])
    if product is None:
        await state.clear()
        return
    try:
        quantity = int(message.text.strip())
    except ValueError:
        await message.answer("تعداد باید عدد باشد.")
        return
    if quantity < product.min_quantity or quantity > product.max_quantity:
        await message.answer(f"تعداد باید بین {product.min_quantity} و {product.max_quantity} باشد.")
        return
    await state.update_data(quantity=quantity)
    await state.set_state(ShopStates.destination)
    await message.answer(f"📌 {html.escape(product.destination_label_fa)}")


@router.message(ShopStates.destination)
async def shop_destination(message: Message, state: FSMContext, session) -> None:
    data = await state.get_data()
    product = await CatalogRepository(session).get_product(data["product_id"])
    if product is None:
        await state.clear()
        return
    try:
        destination = normalize_destination(product.destination_kind.value, message.text or "")
    except Exception as exc:
        await message.answer(str(getattr(exc, "user_message", "مقصد معتبر نیست.")))
        return
    await state.update_data(destination=destination)
    # optional destination note
    await state.set_state(ShopStates.destination_note)
    await message.answer("📝 توضیحات اضافی (اختیاری). اگر ندارید «رد» بفرستید:")


@router.message(ShopStates.destination_note)
async def shop_destination_note(message: Message, state: FSMContext, session) -> None:
    text = (message.text or "").strip()
    note = None if text in {"رد", "نه", "skip", "-"} else text
    await state.update_data(destination_note=note)
    await state.set_state(ShopStates.discount_code)
    await message.answer("🏷 کد تخفیف دارید؟ آن را ارسال کنید یا «رد» بفرستید:")


@router.message(ShopStates.discount_code)
async def shop_discount_code(message: Message, state: FSMContext, session) -> None:
    text = (message.text or "").strip()
    code = None if text in {"رد", "نه", "skip", "-"} else text
    await state.update_data(discount_code=code)
    await state.set_state(ShopStates.payment_method)
    await show_order_summary(message, state, session)


async def show_order_summary(message: Message, state: FSMContext, session) -> None:
    data = await state.get_data()
    svc = services(session, get_settings())
    user = await svc["users"].get_by_telegram_id(message.from_user.id)
    quote = await svc["orders"].quote(
        user_id=user.id,
        product_id=data["product_id"],
        quantity=data["quantity"],
        destination=data["destination"],
        destination_note=data.get("destination_note"),
        discount_code=data.get("discount_code"),
        use_store_credit=False,
    )
    await state.update_data(expected_total=quote.total, discount_code=quote.discount.code.code if quote.discount.code else None)
    text = (
        "━━━━━━━━━━━━━━━━━━━━\n"
        "ORDER SUMMARY\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"✦ محصول: {html.escape(quote.product.name_fa)}\n"
        f"✦ تعداد: {quote.quantity}\n"
        f"✦ مقصد: <code>{html.escape(quote.destination)}</code>\n\n"
        f"مبلغ محصول: {quote.subtotal:,} تومان\n"
        f"تخفیف: {quote.discount.amount:,} تومان\n"
        f"اعتبار تخفیف: {quote.store_credit_amount:,} تومان\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"قابل پرداخت: {quote.total:,} تومان\n\n"
        "روش پرداخت را انتخاب کنید:"
    )
    methods = await svc["payments"].available_methods()
    from app.core.enums import PaymentMethod
    from app.services.payment_eligibility_service import PaymentEligibilityService

    allowed = PaymentEligibilityService.allowed_methods(
        quote.product.product_type, "telegram_bot", methods
    )
    filtered_methods = {m: (m in allowed and bool(enabled)) for m, enabled in methods.items()}
    wallet = await svc["wallet"].get(user.id)
    has_wallet = PaymentMethod.WALLET in allowed and wallet.main_balance >= quote.total
    await message.answer(
        text,
        reply_markup=__import__("app.bot.keyboards.shop", fromlist=["payment_method_keyboard"]).payment_method_keyboard(
            filtered_methods, 0, has_wallet
        ),
        parse_mode="HTML",
    )
    # order not created yet; store quote data only; actual order created on payment selection
    await state.update_data(quote_total=quote.total)


@router.callback_query(ShopStates.payment_method, OrderCB.filter())
async def shop_paywallet(callback: CallbackQuery, callback_data: OrderCB, state: FSMContext, session) -> None:
    # handled in payments handler via OrderCB action paywallet
    await callback.answer()
    from app.bot.handlers.payments import handle_paywallet

    await handle_paywallet(callback, callback_data, state, session)
