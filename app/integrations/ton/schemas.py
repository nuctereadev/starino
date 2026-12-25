from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class TonMessage:
    source: str | None
    destination: str | None
    value_nanotons: int | None
    body: str | None
    msg_type: str | None
    created_lt: int | None


@dataclass(frozen=True)
class TonTransaction:
    account: str
    logical_time: int
    utime: int
    fee: int
    transaction_hash: str | None
    in_msg: TonMessage | None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class IncomingTonTransfer:
    transaction_hash: str
    logical_time: int
    source_address: str | None
    destination_address: str
    amount_nanotons: int
    comment: str | None
    transaction_timestamp: int
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TonCenterResult:
    ok: bool
    result: Any
    error: str | None = None


def nanotons_to_ton(nanotons: int) -> Decimal:
    return (Decimal(nanotons) / Decimal(1_000_000_000)).quantize(Decimal("0.000000001"))
