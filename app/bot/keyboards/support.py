from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.bot.callbacks import NavCB, SupportCB


def support_keyboard(indirect_url: str, community_url: str) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="🎫 ثبت تیکت", callback_data=SupportCB(action="new").pack())],
    ]
    if indirect_url:
        rows.append([InlineKeyboardButton(text="💬 پشتیبانی غیرمستقیم", url=indirect_url)])
    if community_url:
        rows.append([InlineKeyboardButton(text="👥 گروه کاربران", url=community_url)])
    rows.append([InlineKeyboardButton(text="⌂ منوی اصلی", callback_data=NavCB(to="main").pack())])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def ticket_list_keyboard(tickets: list) -> InlineKeyboardMarkup:
    rows = []
    for ticket in tickets:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"#{ticket.ticket_number} · {ticket.status.value}",
                    callback_data=SupportCB(action="open", ticket_id=ticket.id).pack(),
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="← بازگشت", callback_data=NavCB(to="support").pack())])
    return InlineKeyboardMarkup(inline_keyboard=rows)
