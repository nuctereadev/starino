from __future__ import annotations

import secrets
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import transaction
from app.core.enums import SupportSenderType, SupportTicketStatus
from app.core.exceptions import InvalidStateError, NotFoundError, ValidationError
from app.models import SupportMessage, SupportTicket
from app.models.base import utcnow
from app.repositories.support_repository import SupportRepository
from app.utils.text import clean_text


@dataclass
class TicketThread:
    ticket: SupportTicket
    messages: list[SupportMessage]


class SupportService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = SupportRepository(session)

    def _ticket_number(self) -> str:
        return f"SUP-{secrets.token_hex(4).upper()}"

    async def create_ticket(self, user_id: int, subject: str, message: str) -> TicketThread:
        try:
            subject = clean_text(subject, min_length=3, max_length=200)
            message = clean_text(message, min_length=5, max_length=2000)
        except ValueError as exc:
            raise ValidationError("موضوع یا متن تیکت معتبر نیست.") from exc
        async with transaction(self.session):
            ticket = await self.repo.create_ticket(
                ticket_number=self._ticket_number(),
                user_id=user_id,
                subject=subject,
                status=SupportTicketStatus.OPEN,
                last_message_at=utcnow(),
            )
            first = await self.repo.add_message(
                ticket_id=ticket.id,
                sender_type=SupportSenderType.USER,
                sender_user_id=user_id,
                text=message,
                created_at=utcnow(),
            )
            return TicketThread(ticket=ticket, messages=[first])

    async def my_tickets(self, user_id: int, limit: int = 10) -> list[SupportTicket]:
        async with transaction(self.session):
            return await self.repo.user_tickets(user_id, limit)

    async def get_mine(self, ticket_id: int, user_id: int) -> TicketThread:
        async with transaction(self.session):
            ticket = await self.repo.get_ticket(ticket_id)
            if ticket is None or ticket.user_id != user_id:
                raise NotFoundError("تیکت پیدا نشد.")
            return TicketThread(ticket=ticket, messages=await self.repo.messages(ticket.id))

    async def add_user_message(self, ticket_id: int, user_id: int, text: str) -> SupportMessage:
        try:
            text = clean_text(text, min_length=1, max_length=2000)
        except ValueError as exc:
            raise ValidationError("متن پیام معتبر نیست.") from exc
        async with transaction(self.session):
            ticket = await self.repo.get_ticket(ticket_id, lock=True)
            if ticket is None or ticket.user_id != user_id:
                raise NotFoundError("تیکت پیدا نشد.")
            if ticket.status == SupportTicketStatus.CLOSED:
                raise InvalidStateError("این تیکت بسته شده است.")
            message = await self.repo.add_message(
                ticket_id=ticket.id,
                sender_type=SupportSenderType.USER,
                sender_user_id=user_id,
                text=text,
                created_at=utcnow(),
            )
            ticket.status = SupportTicketStatus.OPEN
            ticket.last_message_at = utcnow()
            return message

    async def open_tickets(self, limit: int = 20) -> list[SupportTicket]:
        async with transaction(self.session):
            return await self.repo.open_tickets(limit)

    async def get_for_admin(self, ticket_id: int) -> TicketThread:
        async with transaction(self.session):
            ticket = await self.repo.get_ticket(ticket_id)
            if ticket is None:
                raise NotFoundError("تیکت پیدا نشد.")
            return TicketThread(ticket=ticket, messages=await self.repo.messages(ticket.id))

    async def admin_reply(
        self,
        ticket_id: int,
        *,
        admin_id: int | None,
        admin_telegram_id: int,
        text: str,
    ) -> SupportMessage:
        try:
            text = clean_text(text, min_length=1, max_length=2000)
        except ValueError as exc:
            raise ValidationError("متن پاسخ معتبر نیست.") from exc
        async with transaction(self.session):
            ticket = await self.repo.get_ticket(ticket_id, lock=True)
            if ticket is None:
                raise NotFoundError("تیکت پیدا نشد.")
            if ticket.status == SupportTicketStatus.CLOSED:
                raise InvalidStateError("این تیکت بسته شده است.")
            message = await self.repo.add_message(
                ticket_id=ticket.id,
                sender_type=SupportSenderType.ADMIN,
                sender_admin_id=admin_id,
                sender_telegram_id=admin_telegram_id,
                text=text,
                created_at=utcnow(),
            )
            ticket.status = SupportTicketStatus.ANSWERED
            ticket.assigned_admin_id = admin_id
            ticket.last_message_at = utcnow()
            return message

    async def close(self, ticket_id: int, *, admin_id: int | None) -> SupportTicket:
        async with transaction(self.session):
            ticket = await self.repo.get_ticket(ticket_id, lock=True)
            if ticket is None:
                raise NotFoundError("تیکت پیدا نشد.")
            if ticket.status == SupportTicketStatus.CLOSED:
                return ticket
            ticket.status = SupportTicketStatus.CLOSED
            ticket.closed_at = utcnow()
            ticket.assigned_admin_id = admin_id
            await self.repo.add_message(
                ticket_id=ticket.id,
                sender_type=SupportSenderType.SYSTEM,
                sender_admin_id=admin_id,
                text="تیکت توسط پشتیبانی بسته شد.",
                created_at=utcnow(),
            )
            return ticket

    async def count_open(self) -> int:
        async with transaction(self.session):
            return await self.repo.count_open()
