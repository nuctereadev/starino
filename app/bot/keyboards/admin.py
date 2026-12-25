from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.bot.callbacks import AdminCB, NavCB


def admin_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📊 داشبورد", callback_data=AdminCB(action="dashboard").pack()),
                InlineKeyboardButton(text="👥 کاربران", callback_data=AdminCB(action="users").pack()),
            ],
            [
                InlineKeyboardButton(text="🛍 محصولات", callback_data=AdminCB(action="catalog").pack()),
                InlineKeyboardButton(text="📦 سفارش‌ها", callback_data=AdminCB(action="orders").pack()),
            ],
            [
                InlineKeyboardButton(text="💳 پرداخت‌ها", callback_data=AdminCB(action="payments").pack()),
                InlineKeyboardButton(text="💰 کیف پول", callback_data=AdminCB(action="wallet").pack()),
            ],
            [
                InlineKeyboardButton(text="👥 معرفی", callback_data=AdminCB(action="referrals").pack()),
                InlineKeyboardButton(text="🏷 تخفیف‌ها", callback_data=AdminCB(action="discounts").pack()),
            ],
            [
                InlineKeyboardButton(text="🎫 پشتیبانی", callback_data=AdminCB(action="support").pack()),
                InlineKeyboardButton(text="⭐ نظرات", callback_data=AdminCB(action="reviews").pack()),
            ],
            [
                InlineKeyboardButton(text="🔐 عضویت اجباری", callback_data=AdminCB(action="membership_settings").pack()),
                InlineKeyboardButton(text="📊 گزارش‌ها", callback_data=AdminCB(action="report_settings").pack()),
            ],
            [
                InlineKeyboardButton(text="⚙️ تنظیمات", callback_data=AdminCB(action="settings").pack()),
                InlineKeyboardButton(text="👤 مدیران", callback_data=AdminCB(action="admins").pack()),
            ],
            [
                InlineKeyboardButton(text="📈 گزارش‌ها", callback_data=AdminCB(action="reports").pack()),
                InlineKeyboardButton(text="🚚 تأمین‌کنندگان", callback_data=AdminCB(action="suppliers").pack()),
            ],
            [InlineKeyboardButton(text="TON Center", callback_data=AdminCB(action="ton_status").pack())],
            [InlineKeyboardButton(text="⌂ منوی اصلی", callback_data=NavCB(to="main").pack())],
        ]
    )


def admin_back_keyboard(section: str = "") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="← پنل مدیریت", callback_data=AdminCB(action="menu").pack())],
            [InlineKeyboardButton(text="⌂ منوی اصلی", callback_data=NavCB(to="main").pack())],
        ]
    )
