from __future__ import annotations

from aiogram import Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.storage.redis import RedisStorage

from app.bot.handlers import (
    account,
    admin,
    membership,
    navigation,
    payments,
    referral,
    shop,
    start,
    support,
    tracking,
)
from app.bot.middlewares.admin import AdminMiddleware
from app.bot.middlewares.db import DbMiddleware
from app.bot.middlewares.errors import ErrorMiddleware
from app.bot.middlewares.membership import MembershipMiddleware
from app.bot.middlewares.throttling import ThrottlingMiddleware
from app.bot.middlewares.user import UserMiddleware
from app.config import Settings
from app.core.database import Database


def create_bot(settings: Settings):
    from aiogram import Bot

    return Bot(
        token=settings.bot_token.get_secret_value(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


def create_storage(settings: Settings):
    if settings.redis_url:
        try:
            return RedisStorage.from_url(settings.redis_url, key_builder=None)
        except Exception:
            pass
    return MemoryStorage()


def create_dispatcher(settings: Settings, database: Database, bot=None) -> Dispatcher:
    storage = create_storage(settings)
    dp = Dispatcher(storage=storage)
    # Outermost first.
    dp.update.outer_middleware.register(ErrorMiddleware())
    dp.update.outer_middleware.register(ThrottlingMiddleware(settings))
    dp.update.outer_middleware.register(DbMiddleware(database))
    dp.update.outer_middleware.register(UserMiddleware(settings))
    dp.update.outer_middleware.register(AdminMiddleware(settings))
    dp.update.outer_middleware.register(MembershipMiddleware())

    dp.include_router(start.router)
    dp.include_router(membership.router)
    dp.include_router(navigation.router)
    dp.include_router(shop.router)
    dp.include_router(payments.router)
    dp.include_router(account.router)
    dp.include_router(referral.router)
    dp.include_router(support.router)
    dp.include_router(tracking.router)
    dp.include_router(admin.router)
    return dp
