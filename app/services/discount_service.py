from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import transaction
from app.core.enums import DiscountKind, DiscountUsageStatus
from app.core.exceptions import PriceChangedError, ValidationError
from app.core.security import generate_discount_code
from app.models import DiscountCode
from app.models.base import utcnow
from app.repositories.discount_repository import DiscountRepository
from app.utils.money import percent_of
from app.utils.validators import validate_discount_code


@dataclass
class DiscountCalculation:
    code: DiscountCode | None
    amount: int


class DiscountService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = DiscountRepository(session)

    async def _calculate(self, code: DiscountCode, user_id: int, subtotal: int, category_id: int | None) -> int:
        now = utcnow()
        if not code.is_active:
            raise ValidationError("کد تخفیف فعال نیست.")
        if code.starts_at and code.starts_at > now:
            raise ValidationError("کد تخفیف هنوز شروع نشده است.")
        if code.expires_at and code.expires_at < now:
            raise ValidationError("کد تخفیف منقضی شده است.")
        if code.usage_limit is not None and code.used_count >= code.usage_limit:
            raise ValidationError("ظرفیت استفاده از این کد تخفیف تکمیل شده است.")
        usages = await self.repo.usage_count(code.id, user_id)
        if usages >= code.per_user_limit:
            raise ValidationError("شما قبلاً از این کد تخفیف استفاده کرده‌اید.")
        if subtotal < code.min_order_amount:
            raise ValidationError(
                f"حداقل مبلغ سفارش برای این کد {code.min_order_amount:,} تومان است."
            )
        if code.category_id is not None and category_id != code.category_id:
            raise ValidationError("این کد تخفیف برای دسته‌بندی محصول انتخابی معتبر نیست.")

        if code.kind == DiscountKind.PERCENT:
            amount = percent_of(subtotal, Decimal(code.percent or 0), maximum=code.max_discount_amount)
        else:
            amount = int(code.amount or 0)
            if code.max_discount_amount:
                amount = min(amount, code.max_discount_amount)
        return max(0, min(amount, subtotal))

    async def calculate(
        self,
        code_value: str | None,
        *,
        user_id: int,
        subtotal: int,
        category_id: int | None,
    ) -> DiscountCalculation:
        if not code_value:
            return DiscountCalculation(code=None, amount=0)
        code_value = validate_discount_code(code_value)
        code = await self.repo.get_by_code(code_value)
        if code is None:
            raise ValidationError("کد تخفیف پیدا نشد.")
        amount = await self._calculate(code, user_id, subtotal, category_id)
        return DiscountCalculation(code=code, amount=amount)

    async def reserve(
        self,
        code_value: str,
        *,
        user_id: int,
        subtotal: int,
        category_id: int | None,
        order_id: int,
    ) -> int:
        existing = await self.repo.get_usage_by_order(order_id)
        if existing is not None:
            if existing.status == DiscountUsageStatus.RELEASED:
                raise ValidationError("این کد تخفیف برای سفارش آزاد شده است.")
            return existing.amount
        code = await self.repo.get_by_code(validate_discount_code(code_value), lock=True)
        if code is None:
            raise ValidationError("کد تخفیف پیدا نشد.")
        amount = await self._calculate(code, user_id, subtotal, category_id)
        code.used_count += 1
        await self.repo.add_usage(
            discount_code_id=code.id,
            user_id=user_id,
            order_id=order_id,
            amount=amount,
            status=DiscountUsageStatus.RESERVED,
        )
        return amount

    async def assert_same_amount(self, expected: int, actual: int) -> None:
        if expected != actual:
            raise PriceChangedError()

    async def release_for_order(self, order_id: int) -> None:
        usage = await self.repo.get_usage_by_order(order_id, lock=True)
        if usage is None or usage.status == DiscountUsageStatus.RELEASED:
            return
        code = await self.repo.get_by_id(usage.discount_code_id, lock=True)
        if code is not None and code.used_count > 0:
            code.used_count -= 1
        usage.status = DiscountUsageStatus.RELEASED

    async def consume_for_order(self, order_id: int) -> None:
        usage = await self.repo.get_usage_by_order(order_id, lock=True)
        if usage is not None and usage.status == DiscountUsageStatus.RESERVED:
            usage.status = DiscountUsageStatus.CONSUMED

    async def create_code(
        self,
        *,
        kind: DiscountKind,
        percent: Decimal | None = None,
        amount: int | None = None,
        min_order_amount: int = 0,
        max_discount_amount: int | None = None,
        usage_limit: int | None = None,
        per_user_limit: int = 1,
        starts_at: datetime | None = None,
        expires_at: datetime | None = None,
        owner_user_id: int | None = None,
        created_by_admin_id: int | None = None,
        category_id: int | None = None,
        code_value: str | None = None,
    ) -> DiscountCode:
        if kind == DiscountKind.PERCENT:
            if percent is None or percent <= 0 or percent > 100:
                raise ValidationError("درصد تخفیف باید بین ۰ تا ۱۰۰ باشد.")
            amount = None
        else:
            if amount is None or amount <= 0:
                raise ValidationError("مبلغ تخفیف باید مثبت باشد.")
            percent = None
        if min_order_amount < 0 or (max_discount_amount is not None and max_discount_amount <= 0):
            raise ValidationError("محدوده مبلغ تخفیف معتبر نیست.")
        if usage_limit is not None and usage_limit <= 0:
            raise ValidationError("سقف استفاده باید مثبت باشد.")
        if per_user_limit <= 0:
            raise ValidationError("سقف استفاده هر کاربر باید مثبت باشد.")
        if starts_at and expires_at and starts_at >= expires_at:
            raise ValidationError("بازه زمانی کد تخفیف معتبر نیست.")

        async with transaction(self.session):
            for _ in range(8):
                candidate = (code_value or generate_discount_code()).upper()
                if await self.repo.get_by_code(candidate) is None:
                    break
            else:
                raise ValidationError("ساخت کد یکتا ممکن نشد؛ دوباره تلاش کنید.")
            return await self.repo.create(
                code=candidate,
                kind=kind,
                percent=percent,
                amount=amount,
                min_order_amount=min_order_amount,
                max_discount_amount=max_discount_amount,
                usage_limit=usage_limit,
                per_user_limit=per_user_limit,
                starts_at=starts_at,
                expires_at=expires_at,
                is_active=True,
                owner_user_id=owner_user_id,
                created_by_admin_id=created_by_admin_id,
                category_id=category_id,
            )

    async def set_active(self, code_id: int, active: bool) -> DiscountCode:
        async with transaction(self.session):
            code = await self.repo.get_by_id(code_id, lock=True)
            if code is None:
                raise ValidationError("کد تخفیف پیدا نشد.")
            code.is_active = active
            return code

    async def list_codes(self, *, active_only: bool = False):
        async with transaction(self.session):
            return await self.repo.list_codes(active_only=active_only)

    async def my_codes(self, user_id: int):
        async with transaction(self.session):
            return await self.repo.user_codes(user_id)

    async def days_left(self, code: DiscountCode) -> int | None:
        if not code.expires_at:
            return None
        return max(0, (code.expires_at - utcnow()).days)

    async def expire_date_from_days(self, days: int) -> datetime:
        return utcnow() + timedelta(days=days)
