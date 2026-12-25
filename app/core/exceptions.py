from __future__ import annotations


class StarinoError(Exception):
    """Base domain error. ``user_message`` is safe to show to customers."""

    code = "starino_error"
    user_message = "خطایی رخ داد. لطفاً دوباره تلاش کنید."

    def __init__(self, message: str | None = None, *, user_message: str | None = None) -> None:
        super().__init__(message or user_message or self.user_message)
        if user_message:
            self.user_message = user_message


class ValidationError(StarinoError):
    code = "validation_error"
    user_message = "اطلاعات واردشده معتبر نیست."


class NotFoundError(StarinoError):
    code = "not_found"
    user_message = "مورد درخواستی پیدا نشد."


class PermissionDeniedError(StarinoError):
    code = "permission_denied"
    user_message = "شما اجازه انجام این عملیات را ندارید."


class AccountRestrictedError(StarinoError):
    code = "account_restricted"
    user_message = "حساب کاربری شما محدود شده است. با پشتیبانی در تماس باشید."


class InsufficientFundsError(StarinoError):
    code = "insufficient_funds"
    user_message = "موجودی کیف پول برای انجام این سفارش کافی نیست."


class PriceChangedError(StarinoError):
    code = "price_changed"
    user_message = "قیمت محصول تغییر کرده است. لطفاً سفارش را دوباره بررسی کنید."


class InvalidStateError(StarinoError):
    code = "invalid_state"
    user_message = "این عملیات در وضعیت فعلی امکان‌پذیر نیست."


class DuplicateOperationError(StarinoError):
    code = "duplicate_operation"
    user_message = "این عملیات قبلاً انجام شده است."


class PaymentError(StarinoError):
    code = "payment_error"
    user_message = "پرداخت ناموفق بود یا تأیید نشد."


class PaymentVerificationError(PaymentError):
    code = "payment_verification_error"
    user_message = "تأیید پرداخت انجام نشد. اگر مبلغ کسر شده است با پشتیبانی تماس بگیرید."


class SupplierError(StarinoError):
    code = "supplier_error"
    user_message = "سفارش برای پردازش دستی ثبت شد."


class SupplierTimeoutError(SupplierError):
    code = "supplier_timeout"


class DeliveryError(StarinoError):
    code = "delivery_error"


class ConfigurationError(StarinoError):
    code = "configuration_error"
    user_message = "این سرویس هنوز توسط مدیر پیکربندی نشده است."


class OutOfStockError(StarinoError):
    code = "out_of_stock"
    user_message = "این محصول در حال حاضر موجود نیست."
