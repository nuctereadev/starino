from __future__ import annotations

from typing import Any

from app.config import Settings
from app.integrations.ton.client import TonCenterClient, TonCenterError
from app.integrations.ton.parser import parse_incoming_transfer
from app.integrations.ton.schemas import IncomingTonTransfer


class TonService:
    def __init__(self, settings: Settings, client: TonCenterClient | None = None) -> None:
        self.settings = settings
        self.client = client or TonCenterClient(settings)

    def configured(self) -> bool:
        return bool(
            self.settings.toncenter_api_key.get_secret_value()
            and self.settings.ton_destination_address.strip()
            and self.settings.toncenter_api_url
        )

    async def check_connectivity(self) -> bool:
        if not self.settings.toncenter_api_key.get_secret_value():
            return False
        try:
            await self.client.get_masterchain_info()
            return True
        except TonCenterError:
            return False

    async def fetch_incoming_transfers(self, *, limit: int = 100) -> list[IncomingTonTransfer]:
        if not self.configured():
            raise TonCenterError("TON monitoring is not configured")
        raw_transactions = await self.client.get_transactions(
            self.settings.ton_destination_address, limit=limit
        )
        transfers: list[IncomingTonTransfer] = []
        for raw in raw_transactions:
            transfer = parse_incoming_transfer(raw, self.settings.ton_destination_address)
            if transfer is not None:
                transfers.append(transfer)
        return transfers

    async def fetch_transactions(self, *, limit: int = 100) -> list[dict[str, Any]]:
        if not self.settings.ton_destination_address.strip():
            raise TonCenterError("TON destination address is not configured")
        return await self.client.get_transactions(self.settings.ton_destination_address, limit=limit)
