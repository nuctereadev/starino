from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class TronTransfer:
    txid: str
    block_number: int | None
    source_address: str | None
    destination_address: str
    asset: str
    amount_base: int
    decimals: int
    timestamp: int
    raw: dict[str, Any] = field(default_factory=dict)

    def amount_decimal(self) -> Decimal:
        return (Decimal(self.amount_base) / Decimal(10 ** self.decimals)).quantize(Decimal("0.000001"))


USDT_TRC20_CONTRACT_MAINNET = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
USDT_TRC20_CONTRACT_NILE = "TXYZopYRdj2D9XRtbG411XZZ3KgrrAW5qT"