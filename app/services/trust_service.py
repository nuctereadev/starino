from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import transaction
from app.core.enums import OrderStatus
from app.models import CustomerReview
from app.repositories.order_repository import OrderRepository
from app.repositories.review_repository import ReviewRepository
from app.repositories.user_repository import UserRepository
from app.services.settings_service import SettingsService


@dataclass
class TrustSnapshot:
    about: str
    services: str
    payment_security: str
    support_hours: str
    indirect_support_url: str
    community_url: str
    official_channels: list[str]
    total_users: int
    completed_orders: int
    total_orders: int
    completion_rate: int
    review_count: int
    average_rating: float
    reviews: list[CustomerReview]


class TrustService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.settings = SettingsService(session)
        self.users = UserRepository(session)
        self.orders = OrderRepository(session)
        self.reviews = ReviewRepository(session)

    async def snapshot(self) -> TrustSnapshot:
        async with transaction(self.session):
            total_users = await self.users.count()
            completed = await self.orders.count(status=OrderStatus.COMPLETED)
            total_orders = await self.orders.count()
            review_count, average = await self.reviews.approved_stats()
            reviews = await self.reviews.approved(5)
            channels_raw = await self.settings.get("official_channels")
            channels = [line.strip() for line in channels_raw.splitlines() if line.strip()]
            completion_rate = int(round((completed / total_orders) * 100)) if total_orders else 0
            return TrustSnapshot(
                about=await self.settings.get("trust_about"),
                services=await self.settings.get("trust_services"),
                payment_security=await self.settings.get("trust_payment_security"),
                support_hours=await self.settings.get("support_hours"),
                indirect_support_url=await self.settings.get("support_indirect_url"),
                community_url=await self.settings.get("support_community_url"),
                official_channels=channels,
                total_users=total_users,
                completed_orders=completed,
                total_orders=total_orders,
                completion_rate=completion_rate,
                review_count=review_count,
                average_rating=average,
                reviews=reviews,
            )
