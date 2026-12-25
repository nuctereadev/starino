"""Promote a Telegram user to an administrator role in the database."""
from __future__ import annotations

import argparse
import asyncio

from app.config import get_settings
from app.core.database import configure_database
from app.core.enums import AdminRole
from app.core.logging import setup_logging
from app.repositories.admin_repository import AdminRepository


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("telegram_id", type=int)
    parser.add_argument("--role", default="admin", choices=["superadmin", "admin", "support"])
    parser.add_argument("--title", default=None)
    args = parser.parse_args()

    settings = get_settings()
    setup_logging(settings.log_level, settings.log_json)
    database = configure_database(settings)
    async with database.session() as session:
        from app.core.database import transaction

        repo = AdminRepository(session)
        async with transaction(session):
            row = await repo.get_by_telegram_id(args.telegram_id)
            role = AdminRole(args.role)
            if row is None:
                row = await repo.create(telegram_id=args.telegram_id, role=role, title=args.title, is_active=True)
            else:
                row.role = role
                row.title = args.title or row.title
                row.is_active = True
        print(f"Admin saved: {row.telegram_id} ({row.role.value})")
    await database.dispose()


if __name__ == "__main__":
    asyncio.run(main())
