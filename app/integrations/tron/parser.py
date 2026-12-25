from __future__ import annotations

from typing import Any

from app.integrations.tron.schemas import USDT_TRC20_CONTRACT_MAINNET, USDT_TRC20_CONTRACT_NILE, TronTransfer

TRX_DECIMALS = 6
USDT_DECIMALS = 6


def parse_native_trx(raw: dict[str, Any], destination_address: str) -> TronTransfer | None:
    txid = raw.get("txID") or raw.get("txid")
    if not txid:
        return None
    ret = raw.get("ret") or []
    if isinstance(ret, list) and ret:
        if (ret[0].get("contractRet") or "").upper() not in {"SUCCESS", ""}:
            return None
    raw_data = raw.get("raw_data") or {}
    contracts = raw_data.get("contract") or []
    if not contracts or not isinstance(contracts, list):
        return None
    contract = contracts[0]
    if contract.get("type") != "TransferContract":
        return None
    value = contract.get("parameter", {}).get("value", {})
    if value.get("to_address") != destination_address:
        return None
    amount = value.get("amount")
    try:
        amount_base = int(amount)
    except (TypeError, ValueError):
        return None
    if amount_base < 0:
        return None
    source = value.get("owner_address")
    block_number = raw.get("block_number")
    timestamp = int(raw.get("block_timestamp") or raw_data.get("timestamp") or 0)
    return TronTransfer(
        txid=str(txid),
        block_number=int(block_number) if block_number is not None else None,
        source_address=source,
        destination_address=destination_address,
        asset="TRX",
        amount_base=amount_base,
        decimals=TRX_DECIMALS,
        timestamp=timestamp,
        raw=raw,
    )


def parse_trc20_transfer(raw: dict[str, Any], destination_address: str, contract_address: str) -> TronTransfer | None:
    txid = raw.get("transaction_id") or raw.get("txID")
    if not txid:
        return None
    token_info = raw.get("token_info") or {}
    if token_info.get("address") and token_info.get("address") != contract_address:
        return None
    if raw.get("type") not in {None, "Transfer"}:
        return None
    if raw.get("to") != destination_address:
        return None
    value = raw.get("value")
    try:
        amount_base = int(value)
    except (TypeError, ValueError):
        return None
    if amount_base < 0:
        return None
    decimals = int(token_info.get("decimals") or USDT_DECIMALS)
    timestamp = int(raw.get("block_timestamp") or 0)
    return TronTransfer(
        txid=str(txid),
        block_number=raw.get("block"),
        source_address=raw.get("from"),
        destination_address=destination_address,
        asset="USDT_TRC20",
        amount_base=amount_base,
        decimals=decimals,
        timestamp=timestamp,
        raw=raw,
    )


def contract_address_for_asset(asset: str, network: str) -> str | None:
    asset = asset.upper()
    if asset == "TRX":
        return None
    if asset == "USDT_TRC20":
        if network == "nile":
            return USDT_TRC20_CONTRACT_NILE
        return USDT_TRC20_CONTRACT_MAINNET
    return None