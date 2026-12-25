from __future__ import annotations

import os
from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

os.environ.setdefault("BOT_TOKEN", "123456:TEST")
os.environ.setdefault("BOT_USERNAME", "starino_test_bot")
os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-characters")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")

from app.config import Settings, get_settings
from app.core.database import transaction
from app.models import Base
from app.repositories.catalog_repository import CatalogRepository
from app.repositories.referral_repository import ReferralRepository
from app.services.settings_service import SettingsService


@pytest.fixture(scope="session")
def settings() -> Settings:
    get_settings.cache_clear()
    return Settings()


@pytest.fixture(autouse=True)
def _patch_settings(settings, monkeypatch):
    monkeypatch.setattr("app.config.get_settings", lambda: settings)
    # Ensure services that import get_settings at call-time see the test settings.
    import app.bot.utils as utils

    monkeypatch.setattr(utils, "get_settings", lambda: settings)


@pytest_asyncio.fixture
async def engine():
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def session(engine) -> AsyncGenerator[AsyncSession, None]:
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as session:
        # Seed defaults
        await SettingsService(session).ensure_defaults()
        cats = await CatalogRepository(session).categories(active_only=False)
        if not cats:
            from app.core.database import transaction

            async with transaction(session):
                for slug, title, icon, order in [
                    ("telegram_stars", "⭐ استارز", "⭐", 1),
                    ("telegram_premium", "💎 پریمیوم", "💎", 2),
                ]:
                    await CatalogRepository(session).create_category(
                        slug=slug, title_fa=title, icon=icon, is_active=True, sort_order=order
                    )
        levels = await ReferralRepository(session).levels(active_only=False)
        if not levels:
            from decimal import Decimal
            from app.core.database import transaction

            async with transaction(session):
                await ReferralRepository(session).create_level(
                    level_number=1, name_fa="سطح ۱", min_volume=0, max_volume=1_000_000,
                    commission_percent=Decimal("5.00"), is_active=True
                )
                await ReferralRepository(session).create_level(
                    level_number=2, name_fa="سطح ۲", min_volume=1_000_000, max_volume=5_000_000,
                    commission_percent=Decimal("6.00"), is_active=True
                )
                await ReferralRepository(session).create_level(
                    level_number=3, name_fa="سطح ۳", min_volume=5_000_000, max_volume=None,
                    commission_percent=Decimal("8.00"), is_active=True
                )
        yield session



