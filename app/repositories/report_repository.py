from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ReportLog


class ReportRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, report_type: str, reference_type: str, reference_id: str) -> ReportLog | None:
        return (
            await self.session.execute(
                select(ReportLog).where(
                    ReportLog.report_type == report_type,
                    ReportLog.reference_type == reference_type,
                    ReportLog.reference_id == reference_id,
                )
            )
        ).scalar_one_or_none()

    async def create(self, **values: Any) -> ReportLog:
        log = ReportLog(**values)
        self.session.add(log)
        await self.session.flush()
        return log

    async def pending(self, limit: int = 20) -> list[ReportLog]:
        return list(
            (
                await self.session.execute(
                    select(ReportLog)
                    .where(ReportLog.status.in_(["pending", "failed"]))
                    .order_by(ReportLog.created_at)
                    .limit(limit)
                )
            ).scalars()
        )

    async def mark_sent(self, log_id: int, message_id: int) -> None:
        log = (await self.session.execute(select(ReportLog).where(ReportLog.id == log_id))).scalar_one_or_none()
        if log is not None:
            log.status = "sent"
            log.message_id = message_id
            log.sent_at = datetime.now(__import__("datetime").timezone.utc)
            log.error = None

    async def mark_failed(self, log_id: int, error: str, retry_minutes: int = 5) -> None:
        from datetime import timedelta

        log = (await self.session.execute(select(ReportLog).where(ReportLog.id == log_id))).scalar_one_or_none()
        if log is not None:
            log.status = "failed"
            log.attempts += 1
            log.error = error[:500]
            log.next_retry_at = datetime.now(UTC) + timedelta(minutes=retry_minutes)