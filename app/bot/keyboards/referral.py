from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.bot.callbacks import NavCB, RefCB


def referral_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📊 آمار", callback_data=RefCB(action="stats").pack()),
                InlineKeyboardButton(text="🎁 برداشت", callback_data=RefCB(action="claim").pack()),
            ],
            [
                InlineKeyboardButton(text="🏷 کدهای من", callback_data=RefCB(action="codes").pack()),
                InlineKeyboardButton(text="✨ ساخت کد", callback_data=RefCB(action="coupon").pack()),
            ],
            [
                InlineKeyboardButton(text="🖼 بنر دعوت", callback_data=RefCB(action="banner").pack()),
                InlineKeyboardButton(text="📋 سطوح", callback_data=RefCB(action="levels").pack()),
            ],
            [InlineKeyboardButton(text="⌂ منوی اصلی", callback_data=NavCB(to="main").pack())],
        ]
    )
