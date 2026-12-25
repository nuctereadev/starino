from __future__ import annotations

import base64
from typing import Any

from app.integrations.ton.schemas import IncomingTonTransfer, TonMessage, TonTransaction


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def decode_comment(body_b64: str | None) -> str | None:
    """Decode a TON text comment from a base64-encoded message body."""
    if not body_b64:
        return None
    try:
        raw = base64.b64decode(body_b64, validate=False)
    except Exception:
        return None
    if len(raw) >= 4 and raw[:4] == b"\x00\x00\x00\x00":
        payload = raw[4:]
    else:
        payload = raw
    if not payload:
        return None
    try:
        return payload.decode("utf-8")
    except UnicodeDecodeError:
        return None


def parse_transaction(raw: dict[str, Any]) -> TonTransaction:
    transaction_id = raw.get("transaction_id") or {}
    in_msg_raw = raw.get("in_msg") or {}
    in_msg = None
    if isinstance(in_msg_raw, dict):
        in_msg = TonMessage(
            source=in_msg_raw.get("source"),
            destination=in_msg_raw.get("destination"),
            value_nanotons=_int(in_msg_raw.get("value")) if in_msg_raw.get("value") is not None else None,
            body=in_msg_raw.get("body"),
            msg_type=in_msg_raw.get("msg_type"),
            created_lt=_int(in_msg_raw.get("created_lt")) if in_msg_raw.get("created_lt") is not None else None,
        )
    tx_hash = transaction_id.get("hash") if isinstance(transaction_id, dict) else raw.get("hash")
    lt = _int(transaction_id.get("lt") if isinstance(transaction_id, dict) else raw.get("lt"), 0)
    if lt == 0:
        lt = _int(raw.get("lt"), 0)
    utime = _int(raw.get("utime") or raw.get("now"), 0)
    fee = _int(raw.get("fee") or raw.get("total_fees"), 0)
    account = str(raw.get("account") or "")
    return TonTransaction(
        account=account,
        logical_time=lt,
        utime=utime,
        fee=fee,
        transaction_hash=str(tx_hash) if tx_hash is not None else None,
        in_msg=in_msg,
        raw=raw,
    )


def parse_incoming_transfer(raw: dict[str, Any], destination_address: str) -> IncomingTonTransfer | None:
    tx = parse_transaction(raw)
    if tx.transaction_hash is None or tx.logical_time <= 0:
        return None
    message = tx.in_msg
    if message is None:
        return None
    if message.msg_type not in {None, "int_msg"}:
        return None
    if message.destination != destination_address:
        return None
    if message.value_nanotons is None or message.value_nanotons < 0:
        return None
    return IncomingTonTransfer(
        transaction_hash=tx.transaction_hash,
        logical_time=tx.logical_time,
        source_address=message.source,
        destination_address=message.destination,
        amount_nanotons=message.value_nanotons,
        comment=decode_comment(message.body),
        transaction_timestamp=tx.utime,
        raw=raw,
    )
