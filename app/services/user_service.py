from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import transaction
from app.core.enums import UserVerificationStatus
from app.core.exceptions import NotFoundError, ValidationError
from app.core.security import generate_referral_code
from app.models import User
from app.models.base import utcnow
from app.repositories.referral_repository import ReferralRepository
from app.repositories.user_repository import UserRepository
from app.repositories.wallet_repository import WalletRepository
from app.utils.validators import normalize_phone


@dataclass
class RegistrationResult:
    user: User
    created: bool
    referrer: User | None = None


class UserService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = UserRepository(session)
        self.wallets = WalletRepository(session)
        self.referrals = ReferralRepository(session)

    def _parse_referral_target(self, start_param: str | None) -> str | None:
        if not start_param:
            return None
        value = start_param.strip()
        if value.startswith("ref_"):
            value = value[4:]
        return value or None

    async def _find_referrer(self, target: str | None) -> User | None:
        if not target:
            return None
        if target.isdigit():
            return await self.repo.get_by_telegram_id(int(target))
        return await self.repo.get_by_referral_code(target)

    async def register(
        self,
        *,
        telegram_id: int,
        first_name: str,
        last_name: str | None,
        username: str | None,
        language_code: str | None,
        start_param: str | None = None,
    ) -> RegistrationResult:
        now = utcnow()
        async with transaction(self.session):
            existing = await self.repo.get_by_telegram_id(telegram_id)
            if existing is not None:
                existing.first_name = first_name or existing.first_name
                existing.last_name = last_name
                existing.username = username
                existing.language_code = language_code
                existing.last_seen_at = now
                return RegistrationResult(user=existing, created=False)

            referrer = await self._find_referrer(self._parse_referral_target(start_param))
            if referrer is not None and referrer.telegram_id == telegram_id:
                referrer = None

            levels = await self.referrals.levels()
            initial_level_id = levels[0].id if levels else None

            for _ in range(10):
                code = generate_referral_code()
                if await self.repo.get_by_referral_code(code) is None:
                    break
            else:
                raise ValidationError("ساخت کد معرف ممکن نشد؛ دوباره تلاش کنید.")

            user: User | None = None
            try:
                async with self.session.begin_nested():
                    user = await self.repo.create(
                        telegram_id=telegram_id,
                        first_name=first_name or "",
                        last_name=last_name,
                        username=username,
                        language_code=language_code,
                        referral_code=code,
                        referred_by_id=referrer.id if referrer else None,
                        referral_level_id=initial_level_id,
                        referral_points=0,
                        last_seen_at=now,
                    )
                    await self.wallets.create(user.id)
                    await self.session.flush()
            except IntegrityError:
                user = await self.repo.get_by_telegram_id(telegram_id)
                if user is None:
                    raise
                return RegistrationResult(user=user, created=False)

            if referrer is not None:
                await self.referrals.create_relationship(
                    referrer_id=referrer.id,
                    referred_id=user.id,
                    source_code=self._parse_referral_target(start_param),
                )
            return RegistrationResult(user=user, created=True, referrer=referrer)

    async def get_by_telegram_id(self, telegram_id: int) -> User | None:
        async with transaction(self.session):
            return await self.repo.get_by_telegram_id(telegram_id)

    async def get_by_id(self, user_id: int) -> User:
        async with transaction(self.session):
            user = await self.repo.get_by_id(user_id)
            if user is None:
                raise NotFoundError("کاربر پیدا نشد.")
            return user

    async def touch(self, user_id: int) -> None:
        async with transaction(self.session):
            user = await self.repo.get_by_id(user_id, lock=True)
            if user is not None:
                user.last_seen_at = utcnow()

    async def set_phone(self, user_id: int, phone: str) -> User:
        normalized = normalize_phone(phone)
        async with transaction(self.session):
            user = await self.repo.get_by_id(user_id, lock=True)
            if user is None:
                raise NotFoundError("کاربر پیدا نشد.")
            user.phone_number = normalized
            user.phone_verified_at = utcnow()
            user.verification_level = max(user.verification_level, 1)
            return user

    async def request_verification(self, user_id: int, note: str) -> None:
        note = (note or "").strip()
        if len(note) < 10:
            raise ValidationError("توضیح درخواست تأیید باید حداقل ۱۰ کاراکتر باشد.")
        if len(note) > 1000:
            raise ValidationError("توضیح درخواست بیش از حد طولانی است.")
        async with transaction(self.session):
            user = await self.repo.get_by_id(user_id, lock=True)
            if user is None:
                raise NotFoundError("کاربر پیدا نشد.")
            pending = await self.repo.pending_verification(user_id)
            if pending is not None:
                raise ValidationError("شما یک درخواست تأیید در انتظار بررسی دارید.")
            await self.repo.create_verification(
                user_id=user_id,
                requested_level=max(2, user.verification_level + 1),
                note=note,
                status=UserVerificationStatus.PENDING,
            )

    async def decide_verification(
        self,
        verification_id: int,
        *,
        approve: bool,
        admin_id: int | None,
        admin_note: str | None = None,
    ) -> User:
        async with transaction(self.session):
            from sqlalchemy import select

            from app.models import UserVerification

            verification = (
                await self.session.execute(
                    select(UserVerification)
                    .where(UserVerification.id == verification_id)
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if verification is None:
                raise NotFoundError("درخواست تأیید پیدا نشد.")
            if verification.status != UserVerificationStatus.PENDING:
                raise ValidationError("این درخواست قبلاً بررسی شده است.")
            user = await self.repo.get_by_id(verification.user_id, lock=True)
            if user is None:
                raise NotFoundError("کاربر پیدا نشد.")
            verification.status = (
                UserVerificationStatus.APPROVED if approve else UserVerificationStatus.REJECTED
            )
            verification.admin_note = admin_note
            verification.reviewed_by_admin_id = admin_id
            verification.reviewed_at = utcnow()
            if approve:
                user.verification_level = max(user.verification_level, verification.requested_level)
            return user

    async def set_blocked(self, user_id: int, blocked: bool, reason: str | None = None) -> User:
        async with transaction(self.session):
            user = await self.repo.get_by_id(user_id, lock=True)
            if user is None:
                raise NotFoundError("کاربر پیدا نشد.")
            user.is_blocked = blocked
            user.blocked_reason = reason if blocked else None
            return user

    async def search(self, query: str):
        async with transaction(self.session):
            return await self.repo.search(query)

    async def latest(self, limit: int = 10):
        async with transaction(self.session):
            return await self.repo.latest(limit)

    async def pending_verifications(self, limit: int = 20):
        async with transaction(self.session):
            return await self.repo.list_pending_verifications(limit)

    async def verification_label(self, level: int) -> str:
        return {0: "تأیید نشده", 1: "تلفن تأییدشده", 2: "هویت تأییدشده"}.get(level, f"سطح {level}")

    async def ensure_wallet(self, user_id: int) -> None:
        async with transaction(self.session):
            await self.wallets.get_or_create(user_id)

    async def mark_terms_accepted(self, user_id: int, when: datetime | None = None) -> None:
        async with transaction(self.session):
            user = await self.repo.get_by_id(user_id, lock=True)
            if user is not None:
                user.terms_accepted_at = when or utcnow()
