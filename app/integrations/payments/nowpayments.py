from __future__ import annotations

import hashlib
import hmac
import json
from decimal import Decimal
from typing import Any

import httpx

from app.config import Settings
from app.core.exceptions import PaymentVerificationError
from app.integrations.payments.base import (
    PaymentCreateContext,
    PaymentInitiation,
    PaymentProvider,
    PaymentProviderError,
    VerifiedPayment,
)
from app.models import Payment


class NowPaymentsProvider(PaymentProvider):
    """NOWPayments invoice API + signed IPN verification.

    Crypto amounts are never invented: the provider issues the invoice. The
    Toman/USD rate is an explicit administrator setting used only for the fiat
    invoice price; payment is confirmed by the provider's signed IPN.
    """

    code = "nowpayments"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def create(self, payment: Payment, context: PaymentCreateContext) -> PaymentInitiation:
        api_key = self.settings.nowpayments_api_key.get_secret_value()
        if not api_key:
            raise PaymentProviderError("NOWPayments API key is not configured")
        if context.fiat_amount is None or context.fiat_amount <= 0:
            raise PaymentProviderError("Crypto fiat conversion rate is not configured")
        body = {
            "price_amount": str(context.fiat_amount),
            "price_currency": context.fiat_currency.lower(),
            "pay_currency": self.settings.nowpayments_pay_currency.lower(),
            "order_id": context.public_id,
            "order_description": context.description[:200],
            "ipn_callback_url": context.callback_url,
            "success_url": context.success_url,
            "cancel_url": context.cancel_url,
        }
        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
                response = await client.post(
                    "https://api.nowpayments.io/v1/invoice",
                    json=body,
                    headers={"x-api-key": api_key, "Content-Type": "application/json"},
                )
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise PaymentProviderError("NOWPayments invoice request failed") from exc
        if response.status_code >= 400 or not data.get("invoice_url"):
            message = data.get("message") if isinstance(data, dict) else None
            raise PaymentProviderError(f"NOWPayments rejected invoice request: {message or response.status_code}")
        invoice_id = str(data.get("id") or "")
        if not invoice_id:
            raise PaymentProviderError("NOWPayments returned no invoice id")
        return PaymentInitiation(
            provider_ref=invoice_id,
            payment_url=data["invoice_url"],
            external_id=invoice_id,
            pay_currency=self.settings.nowpayments_pay_currency.lower(),
            raw={"invoice_id": invoice_id, "price_amount": str(context.fiat_amount)},
        )

    async def verify_redirect(self, payment: Payment, payload: dict[str, Any]) -> VerifiedPayment:
        return VerifiedPayment(verified=False, amount_toman=0, raw=payload)

    def _valid_signature(self, payload: dict[str, Any], raw_body: bytes, headers: dict[str, str]) -> bool:
        secret = self.settings.nowpayments_ipn_secret.get_secret_value()
        if not secret:
            return False
        signature = headers.get("x-nowpayments-sig") or headers.get("X-Nowpayments-Sig") or ""
        if not signature:
            return False
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        expected = hmac.new(secret.encode("utf-8"), canonical, hashlib.sha512).hexdigest()
        if hmac.compare_digest(expected, signature):
            return True
        expected_raw = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha512).hexdigest()
        return hmac.compare_digest(expected_raw, signature)

    async def verify_webhook(
        self, payment: Payment, payload: dict[str, Any], raw_body: bytes, headers: dict[str, str]
    ) -> VerifiedPayment:
        if not self._valid_signature(payload, raw_body, headers):
            raise PaymentVerificationError("NOWPayments signature is invalid")
        status = str(payload.get("payment_status") or "").lower()
        order_id = str(payload.get("order_id") or "")
        if order_id and payment.public_id and order_id != str(payment.public_id):
            raise PaymentVerificationError("NOWPayments order mismatch")
        invoice_id = str(payload.get("invoice_id") or "")
        if invoice_id and payment.provider_ref and invoice_id != payment.provider_ref:
            raise PaymentVerificationError("NOWPayments invoice mismatch")
        if status != "finished":
            return VerifiedPayment(
                verified=False,
                amount_toman=0,
                provider_ref=payment.provider_ref,
                terminal=status in {"failed", "refunded", "expired"},
                raw={"payment_status": status},
            )
        currency = str(payload.get("pay_currency") or "").lower()
        configured = self.settings.nowpayments_pay_currency.lower()
        if currency and currency != configured:
            raise PaymentVerificationError("NOWPayments currency mismatch")
        expected_price = (payment.provider_payload or {}).get("expected_fiat_amount")
        if expected_price is not None:
            try:
                actual_price = Decimal(str(payload.get("price_amount")))
            except Exception as exc:
                raise PaymentVerificationError("NOWPayments price is missing") from exc
            if abs(actual_price - Decimal(str(expected_price))) > Decimal("0.01"):
                raise PaymentVerificationError("NOWPayments amount mismatch")
        transaction_hash = (
            payload.get("payin_hash")
            or payload.get("outcome_hash")
            or payload.get("payment_id")
        )
        return VerifiedPayment(
            verified=True,
            amount_toman=payment.amount,
            provider_ref=payment.provider_ref,
            reference=str(payload.get("payment_id") or ""),
            transaction_hash=str(transaction_hash) if transaction_hash is not None else None,
            raw={
                "payment_status": status,
                "pay_currency": currency,
                "actually_paid": payload.get("actually_paid"),
                "price_amount": payload.get("price_amount"),
                "pay_address": payload.get("pay_address"),
                "payment_id": payload.get("payment_id"),
                "invoice_id": invoice_id,
            },
        )
