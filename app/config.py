from __future__ import annotations

import re
from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Secrets are read only from the environment/.env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Telegram
    bot_token: SecretStr = SecretStr("")
    bot_username: str = ""
    admin_telegram_ids: str = ""
    admin_log_chat_id: int | None = None

    # Runtime
    environment: Literal["development", "test", "production"] = "development"
    secret_key: SecretStr = SecretStr("development-only-secret-key-change-me")
    log_level: str = "INFO"
    log_json: bool = False
    run_worker_in_bot: bool = False

    # Storage
    database_url: str = "sqlite+aiosqlite:///./starino.db"
    db_echo: bool = False
    db_pool_size: int = 10
    db_max_overflow: int = 20
    redis_url: str = ""
    redis_prefix: str = "starino"

    # HTTP callback server
    web_host: str = "0.0.0.0"
    web_port: int = 8080
    public_base_url: str = ""

    # Zarinpal (real gateway adapter; disabled until credentials are provided)
    payment_zarinpal_enabled: bool = False
    payment_zarinpal_merchant_id: str = ""
    payment_zarinpal_sandbox: bool = False

    # NOWPayments (crypto)
    payment_crypto_enabled: bool = False
    nowpayments_api_key: SecretStr = SecretStr("")
    nowpayments_ipn_secret: SecretStr = SecretStr("")
    nowpayments_pay_currency: str = "ton"
    crypto_price_currency: str = "usd"

    # Supplier HTTP
    supplier_timeout_seconds: float = 15.0
    supplier_status_retries: int = 2

    # Mandatory membership
    required_group_id: str = ""
    required_group_username: str = ""
    required_group_invite_url: str = ""
    membership_check_enabled: bool = False
    membership_cache_seconds: int = 120

    # Reporting
    purchase_report_chat_id: int | None = None
    ton_report_chat_id: int | None = None

    # TON Center (read-only monitoring; not a product payment method)
    toncenter_api_key: SecretStr = SecretStr("")
    ton_network: str = "mainnet"
    toncenter_api_url: str = "https://toncenter.com/api/v2"
    ton_destination_address: str = ""
    ton_poll_interval_seconds: int = 30
    ton_monitor_enabled: bool = False
    ton_request_timeout_seconds: float = 15.0
    ton_finality_delay_seconds: int = 60

    # TON direct payment (wallet top-up only; not product checkout)
    payment_ton_enabled: bool = False
    ton_toman_rate: int = 0

    # Telegram Stars payment (wallet top-up only)
    payment_stars_enabled: bool = False
    stars_toman_rate: int = 0

    # Mandatory membership
    required_group_id: str = ""
    required_group_username: str = ""
    required_group_invite_url: str = ""
    membership_check_enabled: bool = False
    membership_cache_ttl_seconds: int = 120

    # Reporting
    report_chat_id: str = ""
    purchase_report_enabled: bool = False
    ton_report_enabled: bool = False

    # TRON payment (wallet top-up only)
    trongrid_api_key: SecretStr = SecretStr("")
    tron_network: str = "mainnet"
    trongrid_api_url: str = "https://api.trongrid.io"
    tron_destination_address: str = ""
    tron_asset: str = "TRX"
    tron_payment_enabled: bool = False
    tron_toman_rate: int = 0
    tron_required_confirmations: int = 19
    tron_poll_interval_seconds: int = 30
    tron_request_timeout_seconds: float = 15.0
    tron_finality_delay_seconds: int = 60

    # Limits
    throttle_messages_per_minute: int = 30
    throttle_callbacks_per_minute: int = 60

    @field_validator("bot_username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        return value.strip().lstrip("@")

    @field_validator("public_base_url")
    @classmethod
    def normalize_base_url(cls, value: str) -> str:
        return value.strip().rstrip("/")

    @field_validator("database_url")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        if value.startswith("postgres://"):
            return value.replace("postgres://", "postgresql+asyncpg://", 1)
        if value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+asyncpg://", 1)
        return value

    @property
    def admin_ids(self) -> set[int]:
        result: set[int] = set()
        for part in re.split(r"[\s,]+", self.admin_telegram_ids.strip()):
            if part.isdigit():
                result.add(int(part))
        return result

    @field_validator("ton_network")
    @classmethod
    def validate_ton_network(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"mainnet", "testnet"}:
            raise ValueError("TON_NETWORK must be 'mainnet' or 'testnet'")
        return value

    @field_validator("toncenter_api_url")
    @classmethod
    def normalize_ton_url(cls, value: str) -> str:
        return value.strip().rstrip("/")

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def ton_configured(self) -> bool:
        return bool(
            self.toncenter_api_key.get_secret_value()
            and self.ton_destination_address.strip()
            and self.toncenter_api_url
        )

    @property
    def tron_configured(self) -> bool:
        asset = self.tron_asset.upper()
        if asset not in {"TRX", "USDT_TRC20"}:
            return False
        return bool(
            self.tron_destination_address.strip()
            and self.trongrid_api_url
            and self.tron_toman_rate > 0
        )

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    def validate_runtime(self) -> None:
        """Fail fast on unsafe production configuration."""
        if not self.is_production:
            return
        if not self.bot_token.get_secret_value():
            raise RuntimeError("BOT_TOKEN is required in production")
        if len(self.secret_key.get_secret_value()) < 32:
            raise RuntimeError("SECRET_KEY must be at least 32 characters in production")
        if self.is_sqlite:
            raise RuntimeError("PostgreSQL is required in production")
        if not self.public_base_url.startswith("https://"):
            raise RuntimeError("PUBLIC_BASE_URL must be an https URL in production")
        if self.payment_zarinpal_enabled and not self.payment_zarinpal_merchant_id:
            raise RuntimeError("ZARINPAL merchant id is required when the gateway is enabled")
        if self.payment_crypto_enabled:
            if not self.nowpayments_api_key.get_secret_value():
                raise RuntimeError("NOWPAYMENTS_API_KEY is required when crypto is enabled")
            if not self.nowpayments_ipn_secret.get_secret_value():
                raise RuntimeError("NOWPAYMENTS_IPN_SECRET is required when crypto is enabled")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
