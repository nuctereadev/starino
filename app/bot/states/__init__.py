from aiogram.fsm.state import State, StatesGroup


class ShopStates(StatesGroup):
    quantity = State()
    destination = State()
    destination_note = State()
    discount_code = State()
    payment_method = State()
    payment_pending = State()


class WalletStates(StatesGroup):
    amount = State()
    receipt = State()


class TrackingStates(StatesGroup):
    code = State()


class SupportStates(StatesGroup):
    subject = State()
    message = State()
    reply = State()


class VerificationStates(StatesGroup):
    note = State()


class ReviewStates(StatesGroup):
    rating = State()
    text = State()


class ReferralStates(StatesGroup):
    coupon_request = State()


class AdminStates(StatesGroup):
    user_search = State()
    wallet_adjust_amount = State()
    wallet_adjust_reason = State()
    product_category = State()
    product_name = State()
    product_price = State()
    product_cost = State()
    product_min = State()
    product_max = State()
    product_destination = State()
    product_supplier = State()
    category_name = State()
    supplier_name = State()
    supplier_code = State()
    supplier_config = State()
    discount_create = State()
    setting_value = State()
    order_refund_reason = State()
    order_fail_reason = State()
    ticket_reply = State()
    review_note = State()
    admin_add_id = State()
    admin_add_role = State()
