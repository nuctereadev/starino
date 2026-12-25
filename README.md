# STARINO — Telegram Digital Services & E-commerce Bot

STARINO is a production-oriented Telegram commerce platform for Telegram-related digital services. It includes a shopping system, wallet and ledger, payment processing, referrals, discounts, support tickets, order tracking, trust information, and an administrative panel.

## Technology stack

- Python 3.12+
- aiogram 3.x
- PostgreSQL
- SQLAlchemy 2.x (async)
- Alembic
- HTTPX
- Pydantic Settings
- Redis (optional, recommended in production)
- pytest / pytest-asyncio
- Docker and Docker Compose

## Project layout

```text
starino/
├── app/
│   ├── main.py
│   ├── config.py
│   ├── bot/
│   ├── core/
│   ├── models/
│   ├── repositories/
│   ├── services/
│   ├── integrations/
│   ├── web/
│   └── utils/
├── migrations/
├── tests/
├── scripts/
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

Business logic lives in `app/services`. Telegram handlers in `app/bot/handlers` are intentionally thin and only coordinate FSM, validation, service calls, and responses.

## Quick start (local development)

1. Create and activate a virtual environment:

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements-dev.txt
```

2. Copy environment configuration:

```bash
cp .env.example .env
```

3. For local tests you can use SQLite. Set in `.env`:

```env
ENVIRONMENT=test
DATABASE_URL=sqlite+aiosqlite:///./starino.db
BOT_TOKEN=123456:TEST
SECRET_KEY=test-secret-key-with-at-least-32-characters
```

4. Run migrations:

```bash
alembic upgrade head
```

5. Bootstrap defaults (categories, referral levels, settings, env admins):

```bash
python -m scripts.bootstrap
```

6. Run the bot:

```bash
python -m app.main
```

## Docker / production

```bash
cp .env.example .env
# fill real secrets
docker compose up -d --build
```

The compose file starts PostgreSQL, Redis, the bot, and a separate worker. The bot container runs migrations and bootstrap on startup.

## Required external credentials

| Integration | Required values | Notes |
|---|---|---|
| Telegram bot | `BOT_TOKEN`, `BOT_USERNAME` | Create via @BotFather |
| Administrators | `ADMIN_TELEGRAM_IDS` | Comma-separated Telegram numeric IDs |
| Public callback URL | `PUBLIC_BASE_URL` | HTTPS URL for payment callbacks |
| Zarinpal | `PAYMENT_ZARINPAL_MERCHANT_ID` | Optional; gateway disabled until set |
| NOWPayments | `NOWPAYMENTS_API_KEY`, `NOWPAYMENTS_IPN_SECRET` | Optional; crypto disabled until set |
| Crypto rate | `crypto_usd_toman_rate` (system setting) | Must be set by an admin before crypto checkout |
| Support links | `support_indirect_url`, `support_community_url` | Optional; leave empty if unused |
| Manual payment card | `manual_card_number`, `manual_card_holder` | Optional; manual payment disabled until configured |
| Suppliers | Encrypted supplier config in database | Configure from admin panel |

No payment provider credentials or wallet addresses are hardcoded. Supplier and payment adapters are replaceable.

## Main menu

The customer-facing menu is Persian and contains:

1. 🛒 خرید محصول
2. ➕ افزایش موجودی
3. 💰 حساب کاربری
4. 👥 زیرمجموعه‌گیری
5. 🤙 پشتیبانی
6. 🔍 پیگیری سفارش
7. 📸 چگونه می‌توانم به شما اعتماد کنم؟

Every submenu has back navigation.

## Product categories

The following categories are seeded by bootstrap:

- Telegram Stars
- Telegram Premium
- TON cryptocurrency
- TRX cryptocurrency
- Telegram Star Gifts
- Telegram Boost
- Star Reactions

Products are created and managed by administrators. The shop is empty until products are added.

## Payment methods

### A. Online gateway (Zarinpal)

- Creates a payment request and redirect link.
- Verification is performed server-side using the provider API.
- The wallet is credited only after successful verification.
- Duplicate callbacks are idempotent.

### B. Manual Rial payment

- Displays configured card details and instructions.
- Customers upload a receipt.
- A pending payment request is created.
- Administrators approve or reject it.
- The wallet is credited only after approval.

### C. Cryptocurrency (NOWPayments)

- Creates a signed invoice.
- Tracks provider references and transaction hashes.
- Credits the wallet only after a verified IPN with a valid signature and finished status.

## Wallet

Each user has:

- Main balance
- Discount balance

All changes are recorded in `wallet_transactions`. Financial mutations are atomic and protected by idempotency keys. Supported operations: deposit, purchase deduction, refund, referral commission, admin adjustment, discount credit, discount consumption.

## Referral system

Each user receives a unique link:

```text
https://t.me/BOT_USERNAME?start=ref_USER_ID
```

Features:

- Invited and qualified referral tracking
- Referral revenue and commission tracking
- Points and levels
- Commission claim flow
- Referral coupon generation
- Discount code management
- Referral banner generation

Default commission levels:

- Level 1: 5%, up to 1,000,000 Toman referral volume
- Level 2: 6%, 1,000,000 to 5,000,000 Toman
- Level 3: 8%, above 5,000,000 Toman

These values are configurable by administrators. Commissions are reversed when qualifying orders are refunded or cancelled.

## Customer support

- Direct support via ticket system
- Indirect support link (configurable)
- Community group link (configurable)
- Ticket creation, replies, and closing

## Order tracking

Users can enter their tracking code and see order details. Access is restricted to the order owner.

## Trust page

The trust page is fully configurable and uses only real statistics from the database: user counts, completed orders, completion rate, approved reviews, and configured channels. No sales numbers or badges are invented.

## Administration

Administrators are configured through `ADMIN_TELEGRAM_IDS` or database roles. The admin panel provides:

- Dashboard
- User management
- Product and category management
- Order management
- Payment review
- Wallet adjustments
- Referral management
- Discount management
- Support management
- Review moderation
- System settings

All financial administrative actions are audit-logged.

## Testing

Run the test suite:

```bash
pytest -q
```

The tests cover registration, product selection, order creation/cancellation, wallet deposits/deductions, payment verification and duplicate callbacks, referral tracking and commissions, discount codes, access control, order tracking, and supplier failures.

## Backups

Use the provided script for PostgreSQL backups:

```bash
bash scripts/backup.sh
```

## Notes

- The database is empty by default. Bootstrap creates only configuration data (categories, referral levels, settings, env admins).
- No fake customer, payment, order, or balance data is generated.
- If an integration is not configured, the affected feature reports that it is unavailable or marks orders for manual processing.
- Automated delivery only occurs through configured suppliers. Unconfigured orders are clearly marked as manual.
