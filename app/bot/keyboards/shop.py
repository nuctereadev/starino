from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.bot.callbacks import NavCB, OrderCB, PayCB, ShopCB
from app.models import Product, ProductCategory


def categories_keyboard(categories: list[ProductCategory]) -> InlineKeyboardMarkup:
    rows = []
    iterator = iter(categories)
    for first in iterator:
        second = next(iterator, None)
        row = [InlineKeyboardButton(text=f"{first.icon} {first.title_fa}", callback_data=ShopCB(action="cat", category_id=first.id).pack())]
        if second is not None:
            row.append(InlineKeyboardButton(text=f"{second.icon} {second.title_fa}", callback_data=ShopCB(action="cat", category_id=second.id).pack()))
        rows.append(row)
    rows.append([InlineKeyboardButton(text="⌂ منوی اصلی", callback_data=NavCB(to="main").pack())])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def products_keyboard(products: list[Product], category_id: int, page: int, has_prev: bool, has_next: bool) -> InlineKeyboardMarkup:
    rows = []
    for product in products:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"• {product.name_fa}  |  {product.price:,} T",
                    callback_data=ShopCB(action="prod", product_id=product.id).pack(),
                )
            ]
        )
    nav = []
    if has_prev:
        nav.append(InlineKeyboardButton(text="◀", callback_data=ShopCB(action="cat", category_id=category_id, page=page - 1).pack()))
    if has_next:
        nav.append(InlineKeyboardButton(text="▶", callback_data=ShopCB(action="cat", category_id=category_id, page=page + 1).pack()))
    if nav:
        rows.append(nav)
    rows.append(
        [InlineKeyboardButton(text="← بازگشت", callback_data=ShopCB(action="back").pack())]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def product_detail_keyboard(product_id: int, category_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✦ خرید این محصول", callback_data=ShopCB(action="buy", product_id=product_id).pack())],
            [
                InlineKeyboardButton(text="← دسته‌بندی", callback_data=ShopCB(action="cat", category_id=category_id).pack()),
                InlineKeyboardButton(text="⌂ منو", callback_data=NavCB(to="main").pack()),
            ],
        ]
    )


def quantity_keyboard(product_id: int, min_q: int, max_q: int) -> InlineKeyboardMarkup:
    values = list(range(min_q, min(max_q, min_q + 8) + 1))
    rows = []
    row = []
    for value in values:
        row.append(InlineKeyboardButton(text=str(value), callback_data=ShopCB(action="qty", product_id=product_id, value=value).pack()))
        if len(row) == 5:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="✎ ورود دستی", callback_data=ShopCB(action="qty", product_id=product_id, value=-1).pack())])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def payment_method_keyboard(methods: dict, order_id: int, has_wallet: bool) -> InlineKeyboardMarkup:
    rows = []
    if has_wallet:
        rows.append([InlineKeyboardButton(text="💳 کیف پول", callback_data=OrderCB(action="paywallet", order_id=order_id).pack())])
    if methods.get("online"):
        rows.append([InlineKeyboardButton(text="🏦 درگاه آنلاین", callback_data=PayCB(action="method", method="online", order_id=order_id).pack())])
    if methods.get("crypto"):
        rows.append([InlineKeyboardButton(text="₿ رمزارز", callback_data=PayCB(action="method", method="crypto", order_id=order_id).pack())])
    if methods.get("manual"):
        rows.append([InlineKeyboardButton(text="🧾 کارت‌به‌کارت", callback_data=PayCB(action="method", method="manual", order_id=order_id).pack())])
    rows.append(
        [
            InlineKeyboardButton(text="🏷 تخفیف", callback_data=OrderCB(action="discount", order_id=order_id).pack()),
            InlineKeyboardButton(text="✕ لغو", callback_data=OrderCB(action="cancel", order_id=order_id).pack()),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def confirm_order_keyboard(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✓ تأیید و پرداخت", callback_data=OrderCB(action="confirm", order_id=order_id).pack())],
            [InlineKeyboardButton(text="← بازگشت", callback_data=OrderCB(action="cancel", order_id=order_id).pack())],
        ]
    )
