from __future__ import annotations

import asyncio
import logging

from app.config import get_settings
from app.core.database import configure_database
from app.core.logging import setup_logging

logger = logging.getLogger(__name__)


async def run_worker() -> None:
    settings = get_settings()
    setup_logging(settings.log_level, settings.log_json)
    database = configure_database(settings)
    from app.bot.bot import create_bot

    bot = create_bot(settings)
    try:
        from app.services.admin_service import AdminService

        async with database.session() as session:
            await AdminService(session, settings).ensure_env_admins()
    except Exception:
        logger.exception("admin bootstrap failed")

    try:
        while True:
            try:
                async with database.session() as session:
                    from app.services.delivery_service import DeliveryService
                    from app.services.order_service import OrderService
                    from app.services.payment_service import PaymentService

                    expired_orders = await OrderService(session).expire_due()
                    expired_payments = await PaymentService(session, settings).expire_due()
                    outcomes = await DeliveryService(session, settings).sync_due()
                    ton_results = []
                    if settings.ton_monitor_enabled:
                        from app.integrations.ton.monitor import TonTransactionMonitor
                        from app.services.ton_payment_service import TonPaymentService

                        monitor = TonTransactionMonitor(settings, database.session_factory)
                        try:
                            ton_results = await monitor.sync()
                        except Exception:
                            logger.exception("TON monitor sync failed")
                        try:
                            async with database.session() as psession:
                                processed = await TonPaymentService(psession).process_finalized_payments()
                                logger.info("TON payments processed: %s", processed)
                        except Exception:
                            logger.exception("TON payment processing failed")

                    tron_results = []
                    if settings.tron_payment_enabled:
                        from app.integrations.tron.monitor import TronTransactionMonitor
                        from app.services.tron_payment_service import TronPaymentService

                        monitor = TronTransactionMonitor(settings, database.session_factory)
                        try:
                            tron_results = await monitor.sync()
                        except Exception:
                            logger.exception("TRON monitor sync failed")
                        try:
                            async with database.session() as psession:
                                processed = await TronPaymentService(psession).process_finalized_payments()
                                logger.info("TRON payments processed: %s", processed)
                        except Exception:
                            logger.exception("TRON payment processing failed")
                    # Process pending group reports
                    try:
                        from app.services.reporting_service import GroupReportingService

                        async with database.session() as rsession:
                            sent = await GroupReportingService(rsession).process_pending(bot)
                        logger.info("worker cycle: reports_sent=%s", sent)
                    except Exception:
                        logger.exception("report processing failed")
                    logger.info(
                        "worker cycle: expired_orders=%s expired_payments=%s synced=%s ton=%s tron=%s",
                        len(expired_orders),
                        len(expired_payments),
                        len(outcomes),
                        len(ton_results),
                        len(tron_results),
                    )
            except Exception:
                logger.exception("worker cycle failed")
            await asyncio.sleep(60)
    finally:
        await bot.session.close()
        await database.dispose()


def main() -> None:
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()
