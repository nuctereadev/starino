from __future__ import annotations

from aiogram.filters.callback_data import CallbackData


class NavCB(CallbackData, prefix="n"):
    to: str  # main, shop, wallet, account, referral, support, tracking, trust, admin


class ShopCB(CallbackData, prefix="s"):
    action: str  # cat, prod, buy, qty, back
    category_id: int = 0
    product_id: int = 0
    page: int = 1
    value: int = 0


class OrderCB(CallbackData, prefix="o"):
    action: str  # confirm, cancel, details, retry, refund, history, paywallet
    order_id: int = 0
    value: str = ""


class PayCB(CallbackData, prefix="p"):
    action: str  # method, topup, receipt, approve, reject, online, crypto, manual
    method: str = ""
    order_id: int = 0
    payment_id: int = 0
    amount: int = 0


class RefCB(CallbackData, prefix="r"):
    action: str  # stats, claim, coupon, banner, levels, level
    value: int = 0
    code: str = ""


class SupportCB(CallbackData, prefix="sup"):
    action: str  # direct, indirect, community, new, open, reply, close
    ticket_id: int = 0


class AdminCB(CallbackData, prefix="a"):
    action: str
    section: str = ""
    id: int = 0
    value: str = ""
    page: int = 1


class ReviewCB(CallbackData, prefix="rev"):
    action: str  # rating, submit, approve, reject
    review_id: int = 0
    value: int = 0


class VerifyCB(CallbackData, prefix="v"):
    action: str
    level: int = 0
    verification_id: int = 0
    approve: bool = True


class MembershipCB(CallbackData, prefix="m"):
    action: str = "verify"
