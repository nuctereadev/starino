from __future__ import annotations

import asyncio
from typing import Any

import httpx

from app.config import Settings
from app.integrations.suppliers.base import (
    SupplierAdapter,
    SupplierError,
    SupplierOrderRequest,
    SupplierState,
    SupplierStatusResult,
    SupplierSubmitResult,
    SupplierTimeoutError,
)


def _get_path(data: Any, path: str | None) -> Any:
    if not path:
        return None
    current = data
    for part in path.split("."):
        if isinstance(current, list):
            try:
                current = current[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(current, dict):
            current = current.get(part)
        else:
            return None
        if current is None:
            return None
    return current


def _substitute(value: Any, context: dict[str, Any]) -> Any:
    if isinstance(value, dict):
        return {key: _substitute(item, context) for key, item in value.items()}
    if isinstance(value, list):
        return [_substitute(item, context) for item in value]
    if isinstance(value, str):
        if value.startswith("$") and value[1:] in context:
            return context[value[1:]]
        result = value
        for key, item in context.items():
            result = result.replace("$" + key, str(item if item is not None else ""))
        return result
    return value


class HttpJsonSupplierAdapter(SupplierAdapter):
    """Configuration-driven HTTP supplier adapter.

    No external API contract is assumed in code. Administrators define the
    endpoint, request template, response mappings and status map. Submission is
    never retried automatically because it may create a duplicate external order.
    Status lookup is a safe GET and may be retried.
    """

    def __init__(self, config: dict[str, Any], credentials: dict[str, Any], settings: Settings) -> None:
        self.config = config
        self.credentials = credentials
        self.settings = settings
        self.base_url = str(config.get("base_url") or "").rstrip("/")
        if not self.base_url or not self.base_url.startswith(("https://", "http://")):
            raise SupplierError("Supplier base_url is not configured correctly")
        self.submit_path = str(config.get("submit_path") or "")
        if not self.submit_path.startswith("/"):
            raise SupplierError("Supplier submit_path must start with /")
        self.status_path = str(config.get("status_path") or "")

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        headers.update({str(k): str(v) for k, v in (self.config.get("headers") or {}).items()})
        headers.update({str(k): str(v) for k, v in (self.credentials.get("headers") or {}).items()})
        api_key = self.credentials.get("api_key")
        if api_key:
            header_name = str(self.config.get("auth_header") or "Authorization")
            prefix = str(self.config.get("auth_prefix") or "Bearer ")
            headers[header_name] = f"{prefix}{api_key}"
        return headers

    def _request_context(self, request: SupplierOrderRequest) -> dict[str, Any]:
        return {
            "order_number": request.order_number,
            "product_code": request.product_code or "",
            "product_name": request.product_name,
            "quantity": request.quantity,
            "destination": request.destination,
            "destination_note": request.destination_note or "",
            "amount_toman": request.amount_toman,
            "idempotency_key": request.idempotency_key,
        }

    def _map_status(self, raw_status: Any) -> SupplierState:
        value = str(raw_status or "").strip().lower()
        mapping = {
            str(k).lower(): str(v).lower()
            for k, v in (self.config.get("status_map") or {}).items()
        }
        mapped = mapping.get(value)
        if mapped in {state.value for state in SupplierState}:
            return SupplierState(mapped)
        delivered = {str(v).lower() for v in self.config.get("delivered_values", [])}
        failed = {str(v).lower() for v in self.config.get("failed_values", [])}
        if value in delivered:
            return SupplierState.DELIVERED
        if value in failed:
            return SupplierState.FAILED
        return SupplierState.PENDING

    async def submit(self, request: SupplierOrderRequest) -> SupplierSubmitResult:
        payload_template = self.config.get("submit_payload") or {}
        payload = _substitute(payload_template, self._request_context(request))
        headers = self._headers()
        headers["Idempotency-Key"] = request.idempotency_key
        try:
            async with httpx.AsyncClient(timeout=self.settings.supplier_timeout_seconds) as client:
                response = await client.post(self.base_url + self.submit_path, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise SupplierTimeoutError("Supplier submission timed out") from exc
        except httpx.HTTPError as exc:
            raise SupplierError("Supplier submission HTTP error") from exc
        if response.status_code >= 500:
            raise SupplierError(f"Supplier server error ({response.status_code})")
        if response.status_code >= 400:
            raise SupplierError(f"Supplier rejected the order ({response.status_code})")
        try:
            data = response.json()
        except ValueError as exc:
            raise SupplierError("Supplier returned a non-JSON response") from exc
        external_id = _get_path(data, self.config.get("external_id_path", "data.id"))
        if external_id is None:
            raise SupplierError("Supplier response is missing an external order id")
        raw_status = _get_path(data, self.config.get("status_path", "data.status"))
        state = self._map_status(raw_status) if raw_status is not None else SupplierState.PENDING
        if state == SupplierState.FAILED:
            return SupplierSubmitResult(
                accepted=True,
                state=SupplierState.FAILED,
                external_id=str(external_id),
                message=str(raw_status),
                raw={},
            )
        return SupplierSubmitResult(
            accepted=True,
            state=state,
            external_id=str(external_id),
            raw={},
        )

    async def get_status(self, external_id: str, request: SupplierOrderRequest) -> SupplierStatusResult:
        if not self.status_path:
            return SupplierStatusResult(state=SupplierState.PENDING, external_id=external_id)
        path = self.status_path.replace("{external_id}", external_id)
        url = self.base_url + path
        attempts = max(1, min(self.settings.supplier_status_retries, 4))
        last_error: Exception | None = None
        for attempt in range(attempts):
            try:
                async with httpx.AsyncClient(timeout=self.settings.supplier_timeout_seconds) as client:
                    response = await client.get(url, headers=self._headers())
                if response.status_code >= 500:
                    raise SupplierError("Supplier status server error")
                if response.status_code >= 400:
                    raise SupplierError("Supplier status lookup failed")
                data = response.json()
                raw_status = _get_path(data, self.config.get("status_path", "data.status"))
                return SupplierStatusResult(
                    state=self._map_status(raw_status),
                    external_id=external_id,
                    message=str(raw_status) if raw_status is not None else None,
                    raw={},
                )
            except (httpx.HTTPError, ValueError, SupplierError) as exc:
                last_error = exc
                if attempt + 1 < attempts:
                    await asyncio.sleep(0.75 * (attempt + 1))
        raise SupplierError("Supplier status lookup failed") from last_error
