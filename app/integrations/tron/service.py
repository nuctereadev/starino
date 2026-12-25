from __future__ import annotations

from app.config import Settings
from app.integrations.tron.client import TronGridClient, TronGridError
from app.integrations.tron.parser import contract_address_for_asset, parse_native_trx, parse_trc20_transfer
from app.integrations.tron.schemas import TronTransfer


class TronService:
    def __init__(self, settings: Settings, client: TronGridClient | None = None) -> None:
        self.settings = settings
        self.client = client or TronGridClient(settings)

    def configured(self) -> bool:
        return bool(self.settings.tron_destination_address.strip() and self.settings.trongrid_api_url and self.settings.tron_toman_rate > 0)

    async def check_connectivity(self) -> bool:
        try:
            await self.client.get_account_transactions(self.settings.tron_destination_address, limit=1)
            return True
        except TronGridError:
            return False

    async def fetch_incoming_transfers(self, *, limit: int = 50) -> list[TronTransfer]:
        if not self.settings.tron_destination_address.strip():
            raise TronGridError("TRON destination address is not configured")
        asset = self.settings.tron_asset.upper()
        if asset == "TRX":
            raw_list = await self.client.get_account_transactions(self.settings.tron_destination_address, limit=limit)
            transfers = []
            for raw in raw_list:
                transfer = parse_native_trx(raw, self.settings.tron_destination_address)
                if transfer is not None:
                    transfers.append(transfer)
            return transfers
        if asset == "USDT_TRC20":
            contract = contract_address_for_asset(asset, self.settings.tron_network)
            if not contract:
                raise TronGridError("USDT contract is not configured for this network")
            raw_list = await self.client.get_trc20_transactions(self.settings.tron_destination_address, contract_address=contract, limit=limit)
            transfers = []
            for raw in raw_list:
                transfer = parse_trc20_transfer(raw, self.settings.tron_destination_address, contract)
                if transfer is not None:
                    transfers.append(transfer)
            return transfers
        raise TronGridError("Unsupported TRON asset")