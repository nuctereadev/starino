"""Bootstrap default configuration without creating customer or financial data."""
from __future__ import annotations

import asyncio

from app.config import get_settings
from app.core.database import configure_database
from app.core.logging import setup_logging
from app.repositories.catalog_repository import CatalogRepository
from app.repositories.referral_repository import ReferralRepository
from app.services.admin_service import AdminService
from app.services.settings_service import SettingsService


async def main() -> None:
    settings = get_settings()
    setup_logging(settings.log_level, settings.log_json)
    database = configure_database(settings)
    async with database.session() as session:
        from app.core.database import transaction

        await SettingsService(session).ensure_defaults()
        await AdminService(session, settings).ensure_env_admins()

        existing_categories = {c.slug for c in await CatalogRepository(session).categories(active_only=False)}
        defaults = [
            ("telegram_stars", "⭐ استارز تلگرام", "خرید استارز", "⭐", 1),
            ("telegram_premium", "💎 پریمیوم تلگرام", "اشتراک پریمیوم", "💎", 2),
            ("ton", "🪙 TON", "خرید TON", "🪙", 3),
            ("trx", "🔷 TRX", "خرید TRX", "🔷", 4),
            ("star_gifts", "🎁 استار گیفت", "هدیه استارز", "🎁", 5),
            ("telegram_boost", "🚀 بوست تلگرام", "بوست کانال", "🚀", 6),
            ("star_reactions", "❤️ ری‌اکشن استارز", "ری‌اکشن", "❤️", 7),
        ]
        async with transaction(session):
            for slug, title, desc, icon, order in defaults:
                if slug not in existing_categories:
                    await CatalogRepository(session).create_category(
                        slug=slug,
                        title_fa=title,
                        description_fa=desc,
                        icon=icon,
                        is_active=True,
                        sort_order=order,
                    )

        levels = await ReferralRepository(session).levels(active_only=False)
        if not levels:
            from decimal import Decimal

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
    await database.dispose()
    print("Bootstrap completed.")


if __name__ == "__main__":
    asyncio.run(main())