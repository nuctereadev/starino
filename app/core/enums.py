from __future__ import annotations

from enum import StrEnum


class UserVerificationStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ProductType(StrEnum):
    DIGITAL = "digital"
    PHYSICAL = "physical"
    EXTERNAL_SERVICE = "external_service"
    WALLET_TOPUP = "wallet_topup"


class DestinationKind(StrEnum):
    TELEGRAM_USERNAME = "telegram_username"
    TELEGRAM_LINK = "telegram_link"
    TON_ADDRESS = "ton_address"
    TRX_ADDRESS = "trx_address"
    CUSTOM_TEXT = "custom_text"


class DeliveryMode(StrEnum):
    AUTO = "auto"
    MANUAL = "manual"


class SupplierAdapterType(StrEnum):
    MANUAL = "manual"
    HTTP_JSON = "http_json"


class OrderStatus(StrEnum):
    AWAITING_PAYMENT = "awaiting_payment"
    PAID = "paid"
    PROCESSING = "processing"
    MANUAL_PENDING = "manual_pending"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REFUNDED = "refunded"


class OrderPaymentStatus(StrEnum):
    UNPAID = "unpaid"
    AWAITING = "awaiting"
    PAID = "paid"
    REFUNDED = "refunded"


class DeliveryStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    MANUAL_PENDING = "manual_pending"
    SUBMITTED = "submitted"
    DELIVERED = "delivered"
    FAILED = "failed"
    CANCELLED = "cancelled"


class PaymentStatus(StrEnum):
    PENDING = "pending"
    AWAITING_REVIEW = "awaiting_review"
    VERIFIED = "verified"
    REJECTED = "rejected"
    EXPIRED = "expired"
    FAILED = "failed"


class PaymentMethod(StrEnum):
    WALLET = "wallet"
    ONLINE_GATEWAY = "online_gateway"
    MANUAL_RIAL = "manual_rial"
    CRYPTO = "crypto"
    TON = "ton"
    TRON = "tron"
    STARS = "stars"


class PaymentPurpose(StrEnum):
    WALLET_TOPUP = "wallet_topup"
    ORDER_SETTLEMENT = "order_settlement"


class WalletTransactionType(StrEnum):
    DEPOSIT = "deposit"
    PURCHASE = "purchase"
    REFUND = "refund"
    REFERRAL_COMMISSION = "referral_commission"
    REFERRAL_REVERSAL = "referral_reversal"
    ADMIN_ADJUSTMENT = "admin_adjustment"
    DISCOUNT_CREDIT = "discount_credit"
    DISCOUNT_CONSUMPTION = "discount_consumption"
    DISCOUNT_REFUND = "discount_refund"


class WalletDirection(StrEnum):
    CREDIT = "credit"
    DEBIT = "debit"


class ReferralCommissionStatus(StrEnum):
    ACCRUED = "accrued"
    CLAIMED = "claimed"
    REVERSED = "reversed"


class DiscountKind(StrEnum):
    PERCENT = "percent"
    FIXED = "fixed"


class DiscountUsageStatus(StrEnum):
    RESERVED = "reserved"
    CONSUMED = "consumed"
    RELEASED = "released"


class SupportTicketStatus(StrEnum):
    OPEN = "open"
    ANSWERED = "answered"
    CLOSED = "closed"


class SupportSenderType(StrEnum):
    USER = "user"
    ADMIN = "admin"
    SYSTEM = "system"


class ReviewStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class AdminRole(StrEnum):
    SUPERADMIN = "superadmin"
    ADMIN = "admin"
    SUPPORT = "support"


class PointReason(StrEnum):
    COMMISSION = "commission"
    COMMISSION_REVERSAL = "commission_reversal"
    COUPON_CREATION = "coupon_creation"
    ADMIN_ADJUSTMENT = "admin_adjustment"


class OrderEventActor(StrEnum):
    USER = "user"
    ADMIN = "admin"
    SYSTEM = "system"
