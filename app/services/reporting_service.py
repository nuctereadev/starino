from __future__ import annotations

import html
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import transaction
from app.models import ReportLog
from app.repositories.report_repository import ReportRepository
from app.services.settings_service import SettingsService


class GroupReportingService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = ReportRepository(session)
        self.settings = SettingsService(session)

    async def _chat_id(self) -> int | None:
        raw = await self.settings.get("report_chat_id", "")
        if not raw:
            raw = await self.settings.get("required_group_id", "")
        if not raw:
            from app.config import get_settings

            raw = str(getattr(get_settings(), "report_chat_id", "") or getattr(get_settings(), "required_group_id", ""))
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None

    async def _enabled(self, key: str, env_attr: str) -> bool:
        db_value = await self.settings.get(key, "")
        if db_value:
            return db_value.strip().lower() in {"1", "true", "yes", "on"}
        from app.config import get_settings

        return bool(getattr(get_settings(), env_attr, False))

    async def enqueue_purchase_report(self, order) -> ReportLog | None:
        if not await self._enabled("purchase_report_enabled", "purchase_report_enabled"):
            return None
        chat_id = await self._chat_id()
        if not chat_id:
            return None
        async with transaction(self.session):
            existing = await self.repo.get("purchase", "order", str(order.id))
            if existing is not None:
                return existing
            item = order.items[0] if getattr(order, "items", None) else None
            product_name = item.product_name if item else "—"
            payload = (
                "⭐ STARINO — Successful Purchase\n\n"
                f"Product: {html.escape(product_name)}\n"
                f"Amount: {order.total_amount:,} Toman\n"
                "Status: Successful\n"
                f"Order ID: #{html.escape(order.order_number)}\n"
                f"Time: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}\n\n"
                "Thank you for using STARINO."
            )
            return await self.repo.create(
                report_type="purchase",
                reference_type="order",
                reference_id=str(order.id),
                chat_id=chat_id,
                status="pending",
                payload=payload,
            )

    async def enqueue_ton_report(self, record) -> ReportLog | None:
        if not await self._enabled("ton_report_enabled", "ton_report_enabled"):
            return None
        chat_id = await self._chat_id()
        if not chat_id:
            return None
        async with transaction(self.session):
            existing = await self.repo.get("ton", "ton_transaction", str(record.id))
            if existing is not None:
                return existing
            payload = (
                "TON — Incoming Transfer\n\n"
                f"Amount: {record.amount_nanotons / 1_000_000_000:.9f} TON\n"
                f"From: {html.escape(_mask(record.source_address or '—'))}\n"
                f"To: {html.escape(_mask(record.destination_address))}\n"
                f"Status: {html.escape(record.status)}\n"
                f"Tx: {html.escape(record.transaction_hash)}\n"
                f"Time: {record.transaction_timestamp.strftime('%Y-%m-%d %H:%M UTC') if record.transaction_timestamp else '—'}\n\n"
                "STARINO TON Monitor"
            )
            return await self.repo.create(
                report_type="ton",
                reference_type="ton_transaction",
                reference_id=str(record.id),
                chat_id=chat_id,
                status="pending",
                payload=payload,
            )

    async def process_pending(self, bot, limit: int = 10) -> int:
        sent = 0
        async with transaction(self.session):
            logs = await self.repo.pending(limit)
        for log in logs:
            if log.next_retry_at is not None and log.next_retry_at > datetime.now(UTC):
                continue
            try:
                message = await bot.send_message(log.chat_id, log.payload, parse_mode="HTML")
                async with transaction(self.session):
                    await self.repo.mark_sent(log.id, message.message_id)
                sent += 1
            except Exception as exc:
                async with transaction(self.session):
                    await self.repo.mark_failed(log.id, str(exc))
        return sent


def _mask(value: str) -> str:
    if not value or value == "—":
        return "—"
    if len(value) <= 12:
        return value[:4] + "…" + value[-4:]
    return value[:8] + "…" + value[-6:]
