from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

from app.bot.callbacks import NavCB


def main_reply_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🛒 خرید محصول"), KeyboardButton(text="➕ افزایش موجودی")],
            [KeyboardButton(text="💰 حساب کاربری"), KeyboardButton(text="👥 زیرمجموعه‌گیری")],
            [KeyboardButton(text="🤙 پشتیبانی"), KeyboardButton(text="🔍 پیگیری سفارش")],
            [KeyboardButton(text="📸 چگونه می‌توانم به شما اعتماد کنم؟")],
        ],
        resize_keyboard=True,
        input_field_placeholder="STARINO — یک گزینه را انتخاب کنید",
    )


def back_to_main_inline() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="⌂ منوی اصلی", callback_data=NavCB(to="main").pack())]]
    )


def cancel_inline(callback_data: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="✕ لغو", callback_data=callback_data)]]
    )


def pagination_row(prev_cb: str | None, next_cb: str | None) -> list[InlineKeyboardButton]:
    row = []
    if prev_cb:
        row.append(InlineKeyboardButton(text="◀ قبلی", callback_data=prev_cb))
    if next_cb:
        row.append(InlineKeyboardButton(text="بعدی ▶", callback_data=next_cb))
    return row
