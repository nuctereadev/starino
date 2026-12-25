from __future__ import annotations

from app.core.enums import PaymentMethod, ProductType


class PaymentEligibilityService:
    """Centralized, server-side payment eligibility rules."""

    @staticmethod
    def allowed_methods(product_type: ProductType | str, sales_channel: str, available_methods: dict[PaymentMethod, bool]) -> set[PaymentMethod]:
        product_type = ProductType(product_type) if not isinstance(product_type, ProductType) else product_type
        available = {method for method, enabled in available_methods.items() if enabled}

        # Mandatory platform restriction for digital products sold in Telegram.
        if sales_channel == "telegram_bot" and product_type == ProductType.DIGITAL:
            return available & {PaymentMethod.STARS}

        if product_type == ProductType.WALLET_TOPUP:
            return available

        # Other product types may use any configured method.
        return available

    @staticmethod
    def is_allowed(product_type: ProductType | str, sales_channel: str, method: PaymentMethod, available_methods: dict[PaymentMethod, bool]) -> bool:
        return method in PaymentEligibilityService.allowed_methods(product_type, sales_channel, available_methods)