from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import SupportTicketStatus
from app.models import SupportMessage, SupportTicket


class SupportRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_ticket(self, **values) -> SupportTicket:
        ticket = SupportTicket(**values)
        self.session.add(ticket)
        await self.session.flush()
        return ticket

    async def get_ticket(self, ticket_id: int, *, lock: bool = False) -> SupportTicket | None:
        stmt = select(SupportTicket).where(SupportTicket.id == ticket_id)
        if lock:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_ticket_by_number(self, number: str) -> SupportTicket | None:
        return (
            await self.session.execute(
                select(SupportTicket).where(SupportTicket.ticket_number == number)
            )
        ).scalar_one_or_none()

    async def user_tickets(self, user_id: int, limit: int = 10) -> list[SupportTicket]:
        return list(
            (
                await self.session.execute(
                    select(SupportTicket)
                    .where(SupportTicket.user_id == user_id)
                    .order_by(SupportTicket.updated_at.desc())
                    .limit(limit)
                )
            ).scalars()
        )

    async def open_tickets(self, limit: int = 20) -> list[SupportTicket]:
        return list(
            (
                await self.session.execute(
                    select(SupportTicket)
                    .where(SupportTicket.status != SupportTicketStatus.CLOSED)
                    .order_by(SupportTicket.last_message_at.asc())
                    .limit(limit)
                )
            ).scalars()
        )

    async def add_message(self, **values) -> SupportMessage:
        message = SupportMessage(**values)
        self.session.add(message)
        await self.session.flush()
        return message

    async def messages(self, ticket_id: int, limit: int = 50) -> list[SupportMessage]:
        return list(
            (
                await self.session.execute(
                    select(SupportMessage)
                    .where(SupportMessage.ticket_id == ticket_id)
                    .order_by(SupportMessage.created_at.asc())
                    .limit(limit)
                )
            ).scalars()
        )

    async def count_open(self) -> int:
        return int(
            (
                await self.session.execute(
                    select(func.count(SupportTicket.id)).where(
                        SupportTicket.status != SupportTicketStatus.CLOSED
                    )
                )
            ).scalar_one()
        )
