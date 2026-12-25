from __future__ import annotations

import asyncio
import logging
from decimal import Decimal

from aiohttp import web

from app.bot.bot import create_bot, create_dispatcher
from app.config import get_settings
from app.core.database import configure_database
from app.core.logging import setup_logging
from app.web.server import create_web_app

logger = logging.getLogger(__name__)


async def main() -> None:
    settings = get_settings()
    settings.validate_runtime()
    setup_logging(settings.log_level, settings.log_json)

    database = configure_database(settings)
    bot = create_bot(settings)
    dp = create_dispatcher(settings, database, bot)

    try:
        async with database.session() as session:
            from app.services.admin_service import AdminService

            await AdminService(session, settings).ensure_env_admins()
        from app.services.settings_service import SettingsService

        async with database.session() as session:
            await SettingsService(session).ensure_defaults()
            # Seed required categories if missing (configuration, not customer data).
            from app.repositories.catalog_repository import CatalogRepository

            existing = {c.slug for c in await CatalogRepository(session).categories(active_only=False)}
            defaults = [
                ("telegram_stars", "⭐ استارز تلگرام", "خرید استارز برای کاربر یا کانال", "⭐", 1),
                ("telegram_premium", "💎 پریمیوم تلگرام", "اشتراک پریمیوم تلگرام", "💎", 2),
                ("ton", "🪙 TON", "خرید رمزارز TON", "🪙", 3),
                ("trx", "🔷 TRX", "خرید رمزارز TRX", "🔷", 4),
                ("star_gifts", "🎁 استار گیفت", "هدیه استارز تلگرام", "🎁", 5),
                ("telegram_boost", "🚀 بوست تلگرام", "بوست کانال/گروه", "🚀", 6),
                ("star_reactions", "❤️ ری‌اکشن استارز", "ری‌اکشن با استارز", "❤️", 7),
            ]
            from app.core.database import transaction

            async with transaction(session):
                for slug, title, desc, icon, order in defaults:
                    if slug not in existing:
                        await CatalogRepository(session).create_category(
                            slug=slug,
                            title_fa=title,
                            description_fa=desc,
                            icon=icon,
                            is_active=True,
                            sort_order=order,
                        )
            # Seed referral levels
            from app.repositories.referral_repository import ReferralRepository

            levels = await ReferralRepository(session).levels(active_only=False)
            if not levels:
                async with transaction(session):
                    await ReferralRepository(session).create_level(
                        level_number=1,
                        name_fa="سطح ۱",
                        min_volume=0,
                        max_volume=1_000_000,
                        commission_percent=Decimal("5.00"),
                        is_active=True,
                    )
                    await ReferralRepository(session).create_level(
                        level_number=2,
                        name_fa="سطح ۲",
                        min_volume=1_000_000,
                        max_volume=5_000_000,
                        commission_percent=Decimal("6.00"),
                        is_active=True,
                    )
                    await ReferralRepository(session).create_level(
                        level_number=3,
                        name_fa="سطح ۳",
                        min_volume=5_000_000,
                        max_volume=None,
                        commission_percent=Decimal("8.00"),
                        is_active=True,
                    )
    except Exception:
        logger.exception("bootstrap failed")

    web_app = create_web_app(database, settings, bot)
    runner = web.AppRunner(web_app)
    await runner.setup()
    site = web.TCPSite(runner, settings.web_host, settings.web_port)
    await site.start()
    logger.info("Web callback server started on %s:%s", settings.web_host, settings.web_port)

    worker_task = None
    if settings.run_worker_in_bot:
        from app.worker import run_worker as _run_worker

        async def _worker():
            await _run_worker()

        worker_task = asyncio.create_task(_worker())

    try:
        await dp.start_polling(bot)
    finally:
        if worker_task is not None:
            worker_task.cancel()
        await runner.cleanup()
        await bot.session.close()
        await database.dispose()


if __name__ == "__main__":
    asyncio.run(main())
