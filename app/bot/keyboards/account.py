from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.bot.callbacks import NavCB, OrderCB, ReviewCB, VerifyCB


def account_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📦 سفارش‌ها", callback_data=OrderCB(action="recent").pack()),
                InlineKeyboardButton(text="⏳ در انتظار", callback_data=OrderCB(action="pending").pack()),
            ],
            [
                InlineKeyboardButton(text="📱 شماره تلفن", callback_data=OrderCB(action="phone").pack()),
                InlineKeyboardButton(text="🪪 تأیید هویت", callback_data=VerifyCB(action="request").pack()),
            ],
            [InlineKeyboardButton(text="⭐ ثبت نظر", callback_data=ReviewCB(action="start").pack())],
            [InlineKeyboardButton(text="⌂ منوی اصلی", callback_data=NavCB(to="main").pack())],
        ]
    )


def order_detail_keyboard(order_id: int, *, can_review: bool = False, can_cancel: bool = False) -> InlineKeyboardMarkup:
    rows = []
    if can_cancel:
        rows.append([InlineKeyboardButton(text="✕ لغو سفارش", callback_data=OrderCB(action="cancel", order_id=order_id).pack())])
    if can_review:
        rows.append([InlineKeyboardButton(text="⭐ ثبت نظر", callback_data=ReviewCB(action="start", value=order_id).pack())])
    rows.append([InlineKeyboardButton(text="← بازگشت", callback_data=NavCB(to="account").pack())])
    return InlineKeyboardMarkup(inline_keyboard=rows)
