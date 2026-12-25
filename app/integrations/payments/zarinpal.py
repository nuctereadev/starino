from __future__ import annotations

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


class ZarinpalProvider(PaymentProvider):
    """Zarinpal REST API v4. Amounts are sent in Rial; STARINO stores Toman."""

    code = "zarinpal"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @property
    def _request_url(self) -> str:
        host = "sandbox.zarinpal.com" if self.settings.payment_zarinpal_sandbox else "api.zarinpal.com"
        return f"https://{host}/pg/v4/payment/request.json"

    @property
    def _verify_url(self) -> str:
        host = "sandbox.zarinpal.com" if self.settings.payment_zarinpal_sandbox else "api.zarinpal.com"
        return f"https://{host}/pg/v4/payment/verify.json"

    @property
    def _start_pay(self) -> str:
        host = "sandbox.zarinpal.com" if self.settings.payment_zarinpal_sandbox else "www.zarinpal.com"
        return f"https://{host}/pg/StartPay"

    async def create(self, payment: Payment, context: PaymentCreateContext) -> PaymentInitiation:
        merchant_id = self.settings.payment_zarinpal_merchant_id.strip()
        if not merchant_id:
            raise PaymentProviderError("Zarinpal merchant id is not configured")
        body = {
            "merchant_id": merchant_id,
            "amount": context.amount_toman * 10,
            "callback_url": context.callback_url,
            "description": context.description[:255],
            "metadata": {
                "order_id": context.public_id,
                "order_number": context.order_number or "",
            },
        }
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.post(self._request_url, json=body)
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise PaymentProviderError("Zarinpal request failed") from exc
        inner = data.get("data") or {}
        errors = data.get("errors") or {}
        if response.status_code >= 400 or inner.get("code") not in (100, 101):
            code = errors.get("code") if isinstance(errors, dict) else None
            raise PaymentProviderError(f"Zarinpal rejected the request (code={code})")
        authority = inner.get("authority")
        if not authority:
            raise PaymentProviderError("Zarinpal returned no authority")
        return PaymentInitiation(
            provider_ref=str(authority),
            payment_url=f"{self._start_pay}/{authority}",
            external_id=str(authority),
            raw={"code": inner.get("code")},
        )

    async def verify_redirect(self, payment: Payment, payload: dict[str, Any]) -> VerifiedPayment:
        status = str(payload.get("Status") or payload.get("status") or "")
        authority = str(payload.get("Authority") or payload.get("authority") or "")
        if not payment.provider_ref or authority != payment.provider_ref:
            raise PaymentVerificationError("Zarinpal authority mismatch")
        if status.upper() != "OK":
            return VerifiedPayment(
                verified=False,
                amount_toman=0,
                provider_ref=authority,
                terminal=True,
                raw={"status": status},
            )
        merchant_id = self.settings.payment_zarinpal_merchant_id.strip()
        body = {
            "merchant_id": merchant_id,
            "amount": payment.amount * 10,
            "authority": authority,
        }
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.post(self._verify_url, json=body)
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise PaymentProviderError("Zarinpal verification failed") from exc
        inner = data.get("data") or {}
        code = inner.get("code")
        if code not in (100, 101):
            errors = data.get("errors") or {}
            return VerifiedPayment(
                verified=False,
                amount_toman=0,
                provider_ref=authority,
                terminal=True,
                raw={"code": code, "error_code": errors.get("code") if isinstance(errors, dict) else None},
            )
        ref_id = inner.get("ref_id")
        return VerifiedPayment(
            verified=True,
            amount_toman=payment.amount,
            provider_ref=authority,
            reference=str(ref_id) if ref_id is not None else None,
            transaction_hash=str(ref_id) if ref_id is not None else None,
            already_verified=code == 101,
            raw={"code": code, "ref_id": ref_id, "card_pan": inner.get("card_pan")},
        )
