from __future__ import annotations

from app.integrations.suppliers.base import (
    SupplierAdapter,
    SupplierOrderRequest,
    SupplierState,
    SupplierStatusResult,
    SupplierSubmitResult,
)


class ManualSupplierAdapter(SupplierAdapter):
    async def submit(self, request: SupplierOrderRequest) -> SupplierSubmitResult:
        # Deliberately does not claim success.
        return SupplierSubmitResult(
            accepted=False,
            state=SupplierState.MANUAL,
            message="No automated supplier configured; manual fulfilment required.",
        )

    async def get_status(self, external_id: str, request: SupplierOrderRequest) -> SupplierStatusResult:
        return SupplierStatusResult(state=SupplierState.MANUAL)
