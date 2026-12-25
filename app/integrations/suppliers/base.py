from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class SupplierState(StrEnum):
    PENDING = "pending"
    DELIVERED = "delivered"
    FAILED = "failed"
    MANUAL = "manual"


class SupplierError(Exception):
    """A supplier integration failed; no delivery may be assumed."""


class SupplierTimeoutError(SupplierError):
    """The request may or may not have reached the supplier."""


@dataclass
class SupplierOrderRequest:
    order_number: str
    product_code: str | None
    product_name: str
    quantity: int
    destination: str
    destination_note: str | None
    amount_toman: int
    idempotency_key: str


@dataclass
class SupplierSubmitResult:
    accepted: bool
    state: SupplierState
    external_id: str | None = None
    message: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class SupplierStatusResult:
    state: SupplierState
    external_id: str | None = None
    message: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


class SupplierAdapter(ABC):
    @abstractmethod
    async def submit(self, request: SupplierOrderRequest) -> SupplierSubmitResult:
        raise NotImplementedError

    @abstractmethod
    async def get_status(self, external_id: str, request: SupplierOrderRequest) -> SupplierStatusResult:
        raise NotImplementedError
