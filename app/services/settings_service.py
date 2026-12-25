from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import transaction
from app.core.exceptions import ValidationError
from app.repositories.settings_repository import SettingsRepository


@dataclass(frozen=True)
class SettingDefault:
    value: str
    value_type: str
    description: str


DEFAULT_SETTINGS: dict[str, SettingDefault] = {
    "welcome_text": SettingDefault(
        "به استارینو خوش آمدید 🌟\n\n"
        "فروشگاه دیجیتال خدمات تلگرام؛ خرید استارز، پریمیوم، هدیه استارز، بوست، ری‌اکشن و رمزارز.\n"
        "برای شروع یکی از گزینه‌های منو را انتخاب کنید.",
        "str",
        "متن خوش‌آمدگویی ربات",
    ),
    "main_menu_text": SettingDefault(
        "🏠 منوی اصلی استارینو\n\nیکی از گزینه‌ها را انتخاب کنید:",
        "str",
        "متن منوی اصلی",
    ),
    "trust_about": SettingDefault(
        "استارینو یک فروشگاه دیجیتال برای خدمات مرتبط با تلگرام است. "
        "همه قیمت‌ها از پایگاه داده خوانده می‌شوند و وضعیت هر سفارش قابل پیگیری است.",
        "str",
        "معرفی استارینو در صفحه اعتماد",
    ),
    "trust_services": SettingDefault(
        "خرید استارز، پریمیوم تلگرام، استار گيفت، بوست کانال و ری‌اکشن استارز؛ "
        "همچنین خرید رمزارز TON و TRX بر اساس محصولات فعال فروشگاه.",
        "str",
        "فهرست خدمات در صفحه اعتماد",
    ),
    "trust_payment_security": SettingDefault(
        "پرداخت‌های آنلاین فقط پس از تأیید سمت سرور تأمین‌کننده پرداخت به کیف پول اضافه می‌شوند. "
        "برای پرداخت کارت‌به‌کارت، رسید توسط مدیر بررسی می‌شود. "
        "استارینو هرگز رمز تلگرام، کد ورود یا رمز دوم بانکی را درخواست نمی‌کند.",
        "str",
        "توضیح امنیت پرداخت",
    ),
    "official_channels": SettingDefault("", "str", "کانال‌های رسمی؛ هر خط یک مورد"),
    "support_indirect_url": SettingDefault("", "str", "لینک پشتیبانی غیرمستقیم"),
    "support_community_url": SettingDefault("", "str", "لینک گروه/انجمن کاربران"),
    "support_hours": SettingDefault("پاسخ‌گویی از طریق تیکت‌های همین ربات انجام می‌شود.", "str", "ساعات/شرایط پشتیبانی"),
    "manual_card_number": SettingDefault("", "str", "شماره کارت برای پرداخت دستی"),
    "manual_card_holder": SettingDefault("", "str", "نام صاحب کارت"),
    "manual_bank_name": SettingDefault("", "str", "نام بانک"),
    "manual_payment_instructions": SettingDefault(
        "مبلغ سفارش را به کارت اعلام‌شده واریز کنید و سپس تصویر رسید را در همین ربات ارسال کنید. "
        "تا زمان تأیید مدیر، سفارش در وضعیت در انتظار پرداخت باقی می‌ماند.",
        "str",
        "توضیحات پرداخت کارت‌به‌کارت",
    ),
    "payment_manual_enabled": SettingDefault("true", "bool", "فعال‌بودن پرداخت دستی"),
    "payment_online_enabled": SettingDefault("true", "bool", "فعال‌بودن درگاه آنلاین (نیازمند تنظیمات محیطی)"),
    "payment_crypto_enabled": SettingDefault("true", "bool", "فعال‌بودن پرداخت رمزارزی (نیازمند تنظیمات)"),
    "crypto_usd_toman_rate": SettingDefault("0", "int", "نرخ تومانی هر دلار برای فاکتور رمزارز؛ صفر = غیرفعال"),
    "crypto_note": SettingDefault(
        "مبلغ و آدرس پرداخت توسط ارائه‌دهنده معتبر پرداخت رمزارز ایجاد می‌شود. "
        "پرداخت فقط پس از تأیید رسمی ارائه‌دهنده به کیف پول اضافه می‌شود.",
        "str",
        "توضیح پرداخت رمزارزی",
    ),
    "order_expiry_minutes": SettingDefault("60", "int", "مدت اعتبار سفارش در انتظار پرداخت"),
    "min_topup": SettingDefault("50000", "int", "حداقل افزایش موجودی"),
    "max_topup": SettingDefault("100000000", "int", "حداکثر افزایش موجودی"),
    "referral_hold_hours": SettingDefault("24", "int", "مدت انتظار قبل از قابل‌برداشت‌شدن کمیسیون"),
    "referral_points_per_100k": SettingDefault("1", "int", "امتیاز به‌ازای هر ۱۰۰٬۰۰۰ تومان سود واجد شرایط"),
    "referral_coupon_points_cost": SettingDefault("10", "int", "هزینه ساخت کد تخفیف با امتیاز"),
    "referral_coupon_percent": SettingDefault("5", "int", "درصد کد تخفیف ساخته‌شده با امتیاز"),
    "referral_coupon_max_discount": SettingDefault("500000", "int", "سقف مبلغ کد تخفیف امتیازی"),
    "referral_coupon_expiry_days": SettingDefault("30", "int", "اعتبار کد تخفیف امتیازی"),
    "referral_banner_tagline": SettingDefault("خرید امن خدمات تلگرام", "str", "متن بنر دعوت"),
    "review_auto_publish": SettingDefault("false", "bool", "انتشار خودکار نظرات بدون بررسی مدیر"),
    "verification_instructions": SettingDefault(
        "برای ثبت درخواست تأیید، توضیح کوتاهی از نیاز خود بنویسید. "
        "اطلاعات حساس مانند رمز تلگرام، کد ورود یا رمز بانکی را ارسال نکنید.",
        "str",
        "توضیح فرایند تأیید هویت",
    ),
    "required_group_id": SettingDefault("", "str", "شناسه گروه اجباری"),
    "required_group_username": SettingDefault("", "str", "username گروه اجباری"),
    "required_group_invite_url": SettingDefault("", "str", "لینک دعوت گروه اجباری"),
    "membership_check_enabled": SettingDefault("false", "bool", "فعال‌سازی بررسی عضویت اجباری"),
    "membership_cache_seconds": SettingDefault("120", "int", "مدت کش بررسی عضویت"),
    "purchase_report_chat_id": SettingDefault("", "str", "شناسه گروه/کانال گزارش خرید"),
    "ton_report_chat_id": SettingDefault("", "str", "شناسه گروه/کانال گزارش TON"),
    "membership_cache_ttl": SettingDefault("120", "int", "مدت کش بررسی عضویت (ثانیه)"),
    "report_chat_id": SettingDefault("", "str", "شناسه چت گزارش‌ها"),
    "payment_ton_enabled": SettingDefault("false", "bool", "فعال‌بودن پرداخت TON"),
    "payment_stars_enabled": SettingDefault("false", "bool", "فعال‌بودن پرداخت Telegram Stars"),
    "ton_toman_rate": SettingDefault("0", "int", "نرخ تومانی هر TON"),
    "stars_toman_rate": SettingDefault("0", "int", "نرخ تومانی هر Star"),
    "purchase_report_enabled": SettingDefault("false", "bool", "گزارش خریدهای موفق"),
    "ton_report_enabled": SettingDefault("false", "bool", "گزارش تراکنش‌های TON"),
    "payment_tron_enabled": SettingDefault("false", "bool", "فعال‌بودن پرداخت TRON"),
    "tron_asset": SettingDefault("TRX", "str", "دارایی TRON (TRX یا USDT_TRC20)"),
    "tron_toman_rate": SettingDefault("0", "int", "نرخ تومانی TRON"),
    "tron_destination_address": SettingDefault("", "str", "آدرس مقصد TRON"),
    "referral_terms": SettingDefault(
        "کمیسیون فقط از سود سفارش‌های تکمیل‌شده محاسبه می‌شود و پس از دوره انتظار قابل برداشت است. "
        "در صورت بازگشت وجه یا لغو سفارش، کمیسیون معکوس می‌شود.",
        "str",
        "شرایط برنامه معرفی",
    ),
}


class SettingsService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = SettingsRepository(session)

    async def get(self, key: str, default: str | None = None) -> str:
        setting = await self.repo.get(key)
        if setting is not None:
            return setting.value
        if key in DEFAULT_SETTINGS:
            return DEFAULT_SETTINGS[key].value
        return "" if default is None else default

    async def get_int(self, key: str, default: int = 0) -> int:
        try:
            return int(await self.get(key, str(default)))
        except ValueError:
            return default

    async def get_bool(self, key: str, default: bool = False) -> bool:
        value = (await self.get(key, "true" if default else "false")).strip().lower()
        return value in {"1", "true", "yes", "on"}

    async def get_decimal(self, key: str, default: Decimal = Decimal("0")) -> Decimal:
        try:
            return Decimal(await self.get(key, str(default)))
        except Exception:
            return default

    async def set(self, key: str, value: str, *, admin_id: int | None = None) -> None:
        if key not in DEFAULT_SETTINGS:
            raise ValidationError("این کلید تنظیمات شناخته‌شده نیست.")
        default = DEFAULT_SETTINGS[key]
        if default.value_type == "int":
            try:
                parsed = int(value)
            except ValueError as exc:
                raise ValidationError("مقدار باید عدد صحیح باشد.") from exc
            if parsed < 0:
                raise ValidationError("مقدار نمی‌تواند منفی باشد.")
            value = str(parsed)
        elif default.value_type == "bool":
            value = "true" if value.strip().lower() in {"1", "true", "yes", "on"} else "false"
        if len(value) > 5000:
            raise ValidationError("مقدار بیش از حد طولانی است.")
        async with transaction(self.session):
            await self.repo.upsert(
                key,
                {
                    "value": value,
                    "value_type": default.value_type,
                    "description": default.description,
                    "updated_by_admin_id": admin_id,
                },
            )

    async def all(self):
        return await self.repo.all()

    async def ensure_defaults(self) -> int:
        """Insert missing defaults only. Never overwrite administrator values."""
        created = 0
        from app.config import get_settings as _get_settings

        env_settings = _get_settings()
        env_map = {
            "required_group_id": getattr(env_settings, "required_group_id", ""),
            "required_group_username": getattr(env_settings, "required_group_username", ""),
            "required_group_invite_url": getattr(env_settings, "required_group_invite_url", ""),
            "membership_check_enabled": "true" if getattr(env_settings, "membership_check_enabled", False) else "",
            "report_chat_id": getattr(env_settings, "report_chat_id", ""),
            "purchase_report_enabled": "true" if getattr(env_settings, "purchase_report_enabled", False) else "",
            "ton_report_enabled": "true" if getattr(env_settings, "ton_report_enabled", False) else "",
        }
        async with transaction(self.session):
            existing = {setting.key for setting in await self.repo.all()}
            for key, item in DEFAULT_SETTINGS.items():
                if key not in existing:
                    value = env_map.get(key) or item.value
                    await self.repo.upsert(
                        key,
                        {
                            "value": value,
                            "value_type": item.value_type,
                            "description": item.description,
                        },
                    )
                    created += 1
        return created

    async def manual_payment_configured(self) -> bool:
        return bool(
            (await self.get("manual_card_number")).strip()
            and (await self.get("manual_card_holder")).strip()
            and await self.get_bool("payment_manual_enabled")
        )
