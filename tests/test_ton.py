import asyncio
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import get_settings
from app.integrations.ton.client import TonCenterClient, TonCenterError
from app.integrations.ton.monitor import TonTransactionMonitor
from app.integrations.ton.parser import decode_comment, parse_incoming_transfer, parse_transaction
from app.integrations.ton.schemas import nanotons_to_ton
from app.integrations.ton.schemas import IncomingTonTransfer
from app.integrations.ton.service import TonService


def _transfer(tx_hash="hash1", lt=100, amount=1_000_000_000, comment="hello"):
    return IncomingTonTransfer(
        transaction_hash=tx_hash,
        logical_time=lt,
        source_address="EQsource",
        destination_address="EQdest",
        amount_nanotons=amount,
        comment=comment,
        transaction_timestamp=int(datetime.now(timezone.utc).timestamp()),
        raw={},
    )


@pytest.mark.asyncio
async def test_nanoton_conversion():
    assert nanotons_to_ton(1_000_000_000) == Decimal("1.000000000")
    assert nanotons_to_ton(500_000_000) == Decimal("0.500000000")


@pytest.mark.asyncio
async def test_comment_decoding():
    import base64

    payload = b"\x00\x00\x00\x00hello"
    encoded = base64.b64encode(payload).decode()
    assert decode_comment(encoded) == "hello"
    assert decode_comment(None) is None
    assert decode_comment("not-base64!!!") is None


@pytest.mark.asyncio
async def test_parse_incoming_transfer():
    raw = {
        "account": "EQdest",
        "lt": "100",
        "utime": 1700000000,
        "transaction_id": {"lt": "100", "hash": "abc"},
        "in_msg": {
            "source": "EQsource",
            "destination": "EQdest",
            "value": "1000000000",
            "msg_type": "int_msg",
            "body": __import__("base64").b64encode(b"\x00\x00\x00\x00hi").decode(),
        },
    }
    transfer = parse_incoming_transfer(raw, "EQdest")
    assert transfer is not None
    assert transfer.transaction_hash == "abc"
    assert transfer.amount_nanotons == 1_000_000_000
    assert transfer.comment == "hi"

    # Outgoing / unrelated destination is ignored
    raw["in_msg"]["destination"] = "EQother"
    assert parse_incoming_transfer(raw, "EQdest") is None


@pytest.mark.asyncio
async def test_client_success_and_errors(monkeypatch):
    client = TonCenterClient(get_settings())
    # success
    async def ok_request(method, params=None):
        return {"ok": True, "result": {"last": {"seqno": 1}}}

    monkeypatch.setattr(client, "_request", ok_request)
    info = await client.get_masterchain_info()
    assert info["ok"] is True

    # invalid api key -> TonCenterError
    async def bad_request(method, params=None):
        raise TonCenterError("TON Center request failed: 403")

    monkeypatch.setattr(client, "_request", bad_request)
    with pytest.raises(TonCenterError):
        await client.get_transactions("EQdest")


@pytest.mark.asyncio
async def test_missing_configuration(session, settings):
    settings.ton_monitor_enabled = False
    settings.ton_destination_address = ""
    service = TonService(settings)
    assert service.configured() is False
    with pytest.raises(Exception):
        await service.fetch_incoming_transfers()


@pytest.mark.asyncio
async def test_monitor_duplicate_and_cursor(session, settings, monkeypatch):
    settings.ton_monitor_enabled = True
    settings.ton_network = "mainnet"
    settings.ton_destination_address = "EQdest"
    settings.toncenter_api_key = __import__("pydantic", fromlist=["SecretStr"]).SecretStr("key")
    settings.toncenter_api_url = "https://toncenter.com/api/v2"
    settings.ton_finality_delay_seconds = 0

    service = TonService(settings)

    async def fetch(limit=100):
        return [_transfer()]

    monkeypatch.setattr(service, "fetch_incoming_transfers", fetch)
    async def connectivity():
        return True
    monkeypatch.setattr(service, "check_connectivity", connectivity)

    factory = async_sessionmaker(session.bind, expire_on_commit=False)
    monitor = TonTransactionMonitor(settings, factory, service=service)
    result1 = await monitor.sync()
    assert len(result1) == 1

    # Second sync with the same transfer is idempotent and does not create duplicates
    result2 = await monitor.sync()
    assert len(result2) == 0
    # Only one DB record
    from app.repositories.ton_repository import TonRepository

    async with factory() as s:
        repo = TonRepository(s)
        count = await repo.count("mainnet")
        assert count == 1


@pytest.mark.asyncio
async def test_monitor_status(session, settings, monkeypatch):
    settings.ton_monitor_enabled = True
    settings.ton_network = "mainnet"
    settings.ton_destination_address = "EQdest"
    settings.toncenter_api_key = __import__("pydantic", fromlist=["SecretStr"]).SecretStr("key")
    settings.toncenter_api_url = "https://toncenter.com/api/v2"

    service = TonService(settings)

    async def connectivity():
        return True

    monkeypatch.setattr(service, "check_connectivity", connectivity)
    factory = async_sessionmaker(session.bind, expire_on_commit=False)
    monitor = TonTransactionMonitor(settings, factory, service=service)
    status = await monitor.status()
    assert status["network"] == "mainnet"
    assert status["connectivity"] is True