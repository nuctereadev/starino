from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from app.models import Payment


class PaymentProviderError(Exception):
    """Provider/network failure. The message must never contain credentials."""


@dataclass
class PaymentCreateContext:
    public_id: str
    amount_toman: int
    description: str
    callback_url: str
    success_url: str
    cancel_url: str
    order_number: str | None = None
    fiat_amount: Decimal | None = None
    fiat_currency: str = "usd"


@dataclass
class PaymentInitiation:
    provider_ref: str
    payment_url: str | None = None
    pay_address: str | None = None
    pay_amount: Decimal | None = None
    pay_currency: str | None = None
    external_id: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class VerifiedPayment:
    verified: bool
    amount_toman: int
    provider_ref: str | None = None
    reference: str | None = None
    transaction_hash: str | None = None
    already_verified: bool = False
    terminal: bool = False
    raw: dict[str, Any] = field(default_factory=dict)


class PaymentProvider(ABC):
    code: str

    @abstractmethod
    async def create(self, payment: Payment, context: PaymentCreateContext) -> PaymentInitiation:
        raise NotImplementedError

    @abstractmethod
    async def verify_redirect(self, payment: Payment, payload: dict[str, Any]) -> VerifiedPayment:
        raise NotImplementedError

    async def verify_webhook(
        self, payment: Payment, payload: dict[str, Any], raw_body: bytes, headers: dict[str, str]
    ) -> VerifiedPayment:
        raise PaymentProviderError("webhook verification is not supported by this provider")
