from __future__ import annotations

from app.config import Settings
from app.core.enums import SupplierAdapterType
from app.core.exceptions import ConfigurationError
from app.core.security import decrypt_json
from app.integrations.suppliers.base import SupplierAdapter
from app.integrations.suppliers.http_json import HttpJsonSupplierAdapter
from app.integrations.suppliers.manual import ManualSupplierAdapter
from app.models import Supplier


def get_supplier_adapter(supplier: Supplier | None, settings: Settings) -> SupplierAdapter:
    if supplier is None or not supplier.is_active:
        return ManualSupplierAdapter()
    if supplier.adapter_type == SupplierAdapterType.MANUAL:
        return ManualSupplierAdapter()
    if supplier.adapter_type == SupplierAdapterType.HTTP_JSON:
        try:
            credentials = decrypt_json(supplier.credentials_encrypted or "", settings)
        except ConfigurationError:
            return ManualSupplierAdapter()
        try:
            return HttpJsonSupplierAdapter(supplier.config or {}, credentials, settings)
        except Exception as exc:
            raise ConfigurationError(
                "پیکربندی تأمین‌کننده نامعتبر است؛ سفارش به پردازش دستی منتقل می‌شود."
            ) from exc
    return ManualSupplierAdapter()
