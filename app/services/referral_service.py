from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import transaction
from app.core.enums import DiscountKind, PointReason, ReferralCommissionStatus, WalletTransactionType
from app.core.exceptions import InsufficientFundsError, NotFoundError, ValidationError
from app.models import DiscountCode, Order, ReferralCommission, ReferralLevel, User
from app.models.base import utcnow
from app.repositories.discount_repository import DiscountRepository
from app.repositories.order_repository import OrderRepository
from app.repositories.referral_repository import ReferralRepository
from app.repositories.user_repository import UserRepository
from app.services.discount_service import DiscountService
from app.services.settings_service import SettingsService
from app.services.wallet_service import WalletService
from app.utils.money import percent_of


@dataclass
class ReferralStats:
    invited: int
    qualified: int
    volume: int
    level: ReferralLevel | None
    next_level: ReferralLevel | None
    commission_accrued: int
    commission_claimed: int
    commission_reversed: int
    claimable: int
    points: int
    pending_points: int


@dataclass
class ClaimResult:
    amount: int
    count: int


class ReferralService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = ReferralRepository(session)
        self.users = UserRepository(session)
        self.orders = OrderRepository(session)
        self.settings = SettingsService(session)
        self.wallet = WalletService(session)

    async def levels(self) -> list[ReferralLevel]:
        async with transaction(self.session):
            return await self.repo.levels()

    async def stats(self, user_id: int) -> ReferralStats:
        async with transaction(self.session):
            user = await self.users.get_by_id(user_id)
            if user is None:
                raise NotFoundError("کاربر پیدا نشد.")
            invited = await self.repo.invited_count(user_id)
            qualified = await self.orders.completed_count_for_referrer(user_id)
            volume = await self.orders.referral_volume(user_id)
            levels = await self.repo.levels()
            level = self._level_for_volume(levels, volume)
            next_level = next((item for item in levels if item.min_volume > volume), None)
            totals = await self.repo.commission_totals(user_id)
            claimable = await self._claimable_total(user_id)
            pending_points = sum(
                item.points_awarded
                for item in await self.repo.claimable_commissions(user_id, utcnow())
            )
            return ReferralStats(
                invited=invited,
                qualified=qualified,
                volume=volume,
                level=level,
                next_level=next_level,
                commission_accrued=totals["accrued"],
                commission_claimed=totals["claimed"],
                commission_reversed=totals["reversed"],
                claimable=claimable,
                points=user.referral_points,
                pending_points=pending_points,
            )

    def _level_for_volume(self, levels: list[ReferralLevel], volume: int) -> ReferralLevel | None:
        selected: ReferralLevel | None = None
        for level in levels:
            if level.min_volume <= volume and (level.max_volume is None or volume < level.max_volume):
                selected = level
            elif level.min_volume <= volume:
                selected = level
        return selected

    async def _claimable_total(self, referrer_id: int) -> int:
        total = (
            await self.session.execute(
                select(func.coalesce(func.sum(ReferralCommission.commission_amount), 0)).where(
                    ReferralCommission.referrer_id == referrer_id,
                    ReferralCommission.status == ReferralCommissionStatus.ACCRUED,
                    ReferralCommission.claimable_at <= utcnow(),
                )
            )
        ).scalar_one()
        return int(total)

    async def _points_per_reward(self, base_amount: int) -> int:
        denominator = max(1, await self.settings.get_int("referral_points_per_100k", 1))
        unit = 100_000
        points_per = max(1, denominator)
        return (base_amount // unit) * points_per

    async def _add_points(
        self,
        *,
        user_id: int,
        amount: int,
        reason: PointReason,
        idempotency_key: str,
        description: str,
        reference_type: str | None = None,
        reference_id: str | None = None,
        allow_negative: bool = False,
    ) -> None:
        if amount == 0:
            return
        existing = await self.repo.get_point_by_key(idempotency_key)
        if existing is not None:
            return
        user = await self.users.get_by_id(user_id, lock=True)
        if user is None:
            raise NotFoundError("کاربر پیدا نشد.")
        new_balance = user.referral_points + amount
        if new_balance < 0 and not allow_negative:
            raise InsufficientFundsError("امتیاز کافی برای این عملیات وجود ندارد.")
        user.referral_points = new_balance
        await self.repo.add_points(
            user_id=user_id,
            amount=amount,
            balance_after=new_balance,
            reason=reason,
            reference_type=reference_type,
            reference_id=reference_id,
            idempotency_key=idempotency_key,
            description=description,
            created_at=utcnow(),
        )
        await self.session.flush()

    async def accrue_for_order(
        self, order: Order, *, now: datetime | None = None
    ) -> ReferralCommission | None:
        async with transaction(self.session):
            relationship = await self.repo.get_relationship_by_referred(order.user_id)
            if relationship is None:
                return None
            existing = await self.repo.get_commission_by_order(order.id)
            if existing is not None:
                return existing

            now = now or utcnow()
            volume = await self.orders.referral_volume(relationship.referrer_id)
            await self.session.flush()
            levels = await self.repo.levels()
            level = self._level_for_volume(levels, volume)
            if level is None:
                return None

            referrer = await self.users.get_by_id(relationship.referrer_id, lock=True)
            if referrer is None or referrer.telegram_id == order.user_id:
                return None
            referrer.referral_level_id = level.id

            base = max(0, int(order.profit_amount))
            if base <= 0:
                return None
            commission_amount = percent_of(base, Decimal(level.commission_percent))
            if commission_amount <= 0:
                return None
            hold_hours = max(0, await self.settings.get_int("referral_hold_hours", 24))
            points = await self._points_per_reward(base)

            commission = await self.repo.create_commission(
                relationship_id=relationship.id,
                referrer_id=relationship.referrer_id,
                referred_id=order.user_id,
                order_id=order.id,
                base_amount=base,
                rate_percent=Decimal(level.commission_percent),
                commission_amount=commission_amount,
                points_awarded=points,
                status=ReferralCommissionStatus.ACCRUED,
                claimable_at=now + timedelta(hours=hold_hours),
                created_at=now,
                updated_at=now,
            )
            if relationship.qualified_at is None:
                relationship.qualified_at = now
            await self._add_points(
                user_id=relationship.referrer_id,
                amount=points,
                reason=PointReason.COMMISSION,
                idempotency_key=f"commission_points:{commission.id}",
                description=f"امتیاز کمیسیون سفارش {order.order_number}",
                reference_type="referral_commission",
                reference_id=str(commission.id),
            )
            return commission

    async def claim(self, user_id: int, *, now: datetime | None = None) -> ClaimResult:
        now = now or utcnow()
        async with transaction(self.session):
            commissions = await self.repo.claimable_commissions(user_id, now, lock=True)
            total = 0
            count = 0
            for commission in commissions:
                if commission.status != ReferralCommissionStatus.ACCRUED:
                    continue
                mutation = await self.wallet.credit(
                    user_id,
                    commission.commission_amount,
                    transaction_type=WalletTransactionType.REFERRAL_COMMISSION,
                    idempotency_key=f"referral_commission:{commission.id}",
                    description=f"برداشت کمیسیون سفارش #{commission.order_id}",
                    reference_type="referral_commission",
                    reference_id=str(commission.id),
                )
                if mutation.applied or mutation.transaction is not None:
                    commission.status = ReferralCommissionStatus.CLAIMED
                    commission.claimed_at = now
                    total += commission.commission_amount
                    count += 1
            await self.session.flush()
            return ClaimResult(amount=total, count=count)

    async def reverse_for_order(self, order_id: int, reason: str) -> ReferralCommission | None:
        async with transaction(self.session):
            commission = await self.repo.get_commission_by_order(order_id)
            if commission is None:
                return None
            commission = await self.repo.get_commission(commission.id, lock=True)
            if commission is None or commission.status == ReferralCommissionStatus.REVERSED:
                return commission
            was_claimed = commission.status == ReferralCommissionStatus.CLAIMED
            if was_claimed:
                await self.wallet.debit(
                    commission.referrer_id,
                    commission.commission_amount,
                    transaction_type=WalletTransactionType.REFERRAL_REVERSAL,
                    idempotency_key=f"referral_commission_reversal:{commission.id}",
                    description=f"بازگشت کمیسیون سفارش #{order_id}",
                    reference_type="referral_commission",
                    reference_id=str(commission.id),
                    allow_negative=True,
                )
            await self._add_points(
                user_id=commission.referrer_id,
                amount=-commission.points_awarded,
                reason=PointReason.COMMISSION_REVERSAL,
                idempotency_key=f"commission_points_reversal:{commission.id}",
                description=f"اصلاح امتیاز کمیسیون سفارش #{order_id}",
                reference_type="referral_commission",
                reference_id=str(commission.id),
                allow_negative=True,
            )
            commission.status = ReferralCommissionStatus.REVERSED
            commission.reversed_at = utcnow()
            commission.reversal_reason = reason[:500]
            await self.session.flush()
            return commission

    async def my_commissions(self, user_id: int, limit: int = 20):
        async with transaction(self.session):
            return await self.repo.commissions_for_referrer(user_id, limit=limit)

    async def my_points(self, user_id: int, limit: int = 20):
        async with transaction(self.session):
            return await self.repo.points_history(user_id, limit)

    async def create_coupon_from_points(self, user_id: int, request_id: str) -> tuple[DiscountCode, int]:
        request_id = (request_id or "").strip()
        if not request_id or len(request_id) > 64:
            raise ValidationError("درخواست نامعتبر است.")
        key = f"coupon_creation:{user_id}:{request_id}"
        async with transaction(self.session):
            user = await self.users.get_by_id(user_id, lock=True)
            if user is None:
                raise NotFoundError("کاربر پیدا نشد.")
            existing = await self.repo.get_point_by_key(key)
            if existing is not None and existing.reference_id:
                code = await DiscountRepository(self.session).get_by_id(int(existing.reference_id))
                if code is not None:
                    return code, 0

            cost = await self.settings.get_int("referral_coupon_points_cost", 10)
            if user.referral_points < cost:
                raise InsufficientFundsError(
                    f"برای ساخت کد تخفیف به {cost} امتیاز نیاز دارید."
                )
            percent = Decimal(await self.settings.get_int("referral_coupon_percent", 5))
            max_discount = await self.settings.get_int("referral_coupon_max_discount", 500_000)
            expiry_days = await self.settings.get_int("referral_coupon_expiry_days", 30)

            discount_service = DiscountService(self.session)
            code = await discount_service.create_code(
                kind=DiscountKind.PERCENT,
                percent=percent,
                max_discount_amount=max_discount,
                usage_limit=1,
                per_user_limit=1,
                expires_at=utcnow() + timedelta(days=expiry_days),
                owner_user_id=user_id,
            )
            await self._add_points(
                user_id=user_id,
                amount=-cost,
                reason=PointReason.COUPON_CREATION,
                idempotency_key=key,
                description=f"ساخت کد تخفیف {code.code}",
                reference_type="discount_code",
                reference_id=str(code.id),
            )
            tx = await self.repo.get_point_by_key(key)
            if tx is not None:
                tx.reference_id = str(code.id)
            await self.session.flush()
            return code, cost

    async def list_levels_admin(self):
        async with transaction(self.session):
            return await self.repo.levels(active_only=False)

    async def update_level(
        self,
        level_id: int,
        *,
        min_volume: int,
        max_volume: int | None,
        commission_percent: Decimal,
    ) -> ReferralLevel:
        if min_volume < 0 or commission_percent < 0 or commission_percent > 100:
            raise ValidationError("تنظیمات سطح معرفی معتبر نیست.")
        if max_volume is not None and max_volume <= min_volume:
            raise ValidationError("حداکثر حجم باید بزرگ‌تر از حداقل باشد.")
        async with transaction(self.session):
            level = await self.repo.get_level(level_id, lock=True)
            if level is None:
                raise NotFoundError("سطح معرفی پیدا نشد.")
            level.min_volume = min_volume
            level.max_volume = max_volume
            level.commission_percent = commission_percent
            return level

    async def admin_commissions(self, status: ReferralCommissionStatus | None = None, limit: int = 20):
        async with transaction(self.session):
            return await self.repo.commissions_for_admin(status=status, limit=limit)

    async def get_referrer_of(self, user_id: int) -> User | None:
        async with transaction(self.session):
            relationship = await self.repo.get_relationship_by_referred(user_id)
            if relationship is None:
                return None
            return await self.users.get_by_id(relationship.referrer_id)
