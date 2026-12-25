from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.bot.callbacks import NavCB, PayCB


def wallet_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="➕ افزایش موجودی", callback_data=PayCB(action="topup").pack())],
            [InlineKeyboardButton(text="📜 تراکنش‌ها", callback_data=PayCB(action="transactions").pack())],
            [InlineKeyboardButton(text="⌂ منوی اصلی", callback_data=NavCB(to="main").pack())],
        ]
    )


def topup_method_keyboard(methods: dict | None = None) -> InlineKeyboardMarkup:
    methods = methods or {}
    rows = []
    if methods.get("online", True):
        rows.append([InlineKeyboardButton(text="🏦 آنلاین", callback_data=PayCB(action="topup", method="online").pack())])
    if methods.get("crypto", True):
        rows.append([InlineKeyboardButton(text="₿ رمزارز", callback_data=PayCB(action="topup", method="crypto").pack())])
    if methods.get("ton", False):
        rows.append([InlineKeyboardButton(text="💎 TON", callback_data=PayCB(action="topup", method="ton").pack())])
    if methods.get("tron", False):
        rows.append([InlineKeyboardButton(text="⚡ TRON", callback_data=PayCB(action="topup", method="tron").pack())])
    if methods.get("stars", False):
        rows.append([InlineKeyboardButton(text="⭐ Stars", callback_data=PayCB(action="topup", method="stars").pack())])
    if methods.get("manual", True):
        rows.append([InlineKeyboardButton(text="🧾 کارت‌به‌کارت", callback_data=PayCB(action="topup", method="manual").pack())])
    rows.append([InlineKeyboardButton(text="← بازگشت", callback_data=NavCB(to="wallet").pack())])
    return InlineKeyboardMarkup(inline_keyboard=rows)
