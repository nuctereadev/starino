from __future__ import annotations

import json
from typing import Any

from aiohttp import web

from app.config import Settings
from app.core.database import Database
from app.repositories.user_repository import UserRepository
from app.services.delivery_service import DeliveryService
from app.services.payment_service import PaymentService


def create_web_app(database: Database, settings: Settings, bot: Any) -> web.Application:
    app = web.Application()
    app["database"] = database
    app["settings"] = settings
    app["bot"] = bot

    async def healthz(request: web.Request) -> web.Response:
        ok = await database.healthcheck()
        return web.json_response({"status": "ok" if ok else "degraded"}, status=200 if ok else 503)

    async def zarinpal_callback(request: web.Request) -> web.Response:
        payload = dict(request.query)
        try:
            async with database.session() as session:
                result = await PaymentService(session, settings).verify_redirect("zarinpal", payload)
        except Exception as exc:
            return web.Response(text=f"خطا در تأیید پرداخت: {exc}", status=400)
        if result.success and result.order_settled and result.order_id:
            try:
                async with database.session() as session:
                    await DeliveryService(session, settings).submit(result.order_id)
            except Exception:
                pass
            try:
                async with database.session() as session:
                    user = await UserRepository(session).get_by_id(result.payment.user_id)
                if user is not None:
                    await bot.send_message(
                        user.telegram_id,
                        f"✅ پرداخت شما تأیید شد.\nکد پیگیری سفارش: {result.order_id}",
                    )
            except Exception:
                pass
        if result.success:
            return web.Response(text="پرداخت با موفقیت تأیید شد. می‌توانید به ربات برگردید.", status=200)
        return web.Response(text=result.error or "پرداخت تأیید نشد.", status=400)

    async def nowpayments_ipn(request: web.Request) -> web.Response:
        raw = await request.read()
        try:
            payload = json.loads(raw.decode("utf-8")) if raw else {}
        except json.JSONDecodeError:
            return web.Response(status=400, text="invalid json")
        headers = {key: value for key, value in request.headers.items()}
        try:
            async with database.session() as session:
                result = await PaymentService(session, settings).verify_webhook(
                    "nowpayments", payload, raw, headers
                )
        except Exception:
            return web.Response(status=400, text="verification failed")
        if result.success and result.order_settled and result.order_id:
            try:
                async with database.session() as session:
                    await DeliveryService(session, settings).submit(result.order_id)
            except Exception:
                pass
        return web.Response(status=200, text="ok")

    app.router.add_get("/healthz", healthz)
    app.router.add_get("/payments/zarinpal/callback", zarinpal_callback)
    app.router.add_post("/payments/nowpayments/ipn", nowpayments_ipn)
    return app
