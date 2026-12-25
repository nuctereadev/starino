from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import transaction
from app.core.enums import OrderStatus, ReviewStatus
from app.core.exceptions import InvalidStateError, NotFoundError, ValidationError
from app.models import CustomerReview
from app.models.base import utcnow
from app.repositories.order_repository import OrderRepository
from app.repositories.review_repository import ReviewRepository
from app.services.settings_service import SettingsService
from app.utils.text import clean_text


class ReviewService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = ReviewRepository(session)
        self.orders = OrderRepository(session)
        self.settings = SettingsService(session)

    async def create(self, user_id: int, order_id: int, rating: int, text: str) -> CustomerReview:
        if rating < 1 or rating > 5:
            raise ValidationError("امتیاز باید بین ۱ تا ۵ باشد.")
        try:
            text = clean_text(text, min_length=5, max_length=1000)
        except ValueError as exc:
            raise ValidationError("متن نظر باید بین ۵ تا ۱۰۰۰ کاراکتر باشد.") from exc
        async with transaction(self.session):
            order = await self.orders.get_by_id(order_id)
            if order is None or order.user_id != user_id:
                raise NotFoundError("سفارش پیدا نشد.")
            if order.status != OrderStatus.COMPLETED:
                raise InvalidStateError("فقط سفارش‌های تکمیل‌شده قابل ثبت نظر هستند.")
            existing = await self.repo.get_for_order(order_id)
            if existing is not None:
                raise ValidationError("برای این سفارش قبلاً نظر ثبت کرده‌اید.")
            auto = await self.settings.get_bool("review_auto_publish", False)
            return await self.repo.create(
                user_id=user_id,
                order_id=order_id,
                rating=rating,
                text=text,
                status=ReviewStatus.APPROVED if auto else ReviewStatus.PENDING,
            )

    async def approved(self, limit: int = 5) -> list[CustomerReview]:
        async with transaction(self.session):
            return await self.repo.approved(limit)

    async def stats(self) -> tuple[int, float]:
        async with transaction(self.session):
            return await self.repo.approved_stats()

    async def pending(self, limit: int = 20) -> list[CustomerReview]:
        async with transaction(self.session):
            return await self.repo.pending(limit)

    async def pending_count(self) -> int:
        async with transaction(self.session):
            return await self.repo.count_pending()

    async def decide(
        self, review_id: int, *, approve: bool, admin_id: int | None, note: str | None = None
    ) -> CustomerReview:
        async with transaction(self.session):
            review = await self.repo.get(review_id, lock=True)
            if review is None:
                raise NotFoundError("نظر پیدا نشد.")
            if review.status != ReviewStatus.PENDING:
                raise ValidationError("این نظر قبلاً بررسی شده است.")
            review.status = ReviewStatus.APPROVED if approve else ReviewStatus.REJECTED
            review.reviewed_by_admin_id = admin_id
            review.reviewed_at = utcnow()
            review.admin_note = (note or "")[:500] or None
            return review

    async def for_order(self, order_id: int) -> CustomerReview | None:
        async with transaction(self.session):
            return await self.repo.get_for_order(order_id)
