from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


class TronGridError(Exception):
    pass


class TronGridRateLimitError(TronGridError):
    pass


class TronGridClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.base_url = settings.trongrid_api_url.rstrip("/")
        self.api_key = settings.trongrid_api_key.get_secret_value()
        self.timeout = settings.tron_request_timeout_seconds
        self.max_retries = 3

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["TRON-PRO-API-KEY"] = self.api_key
        return headers

    async def _request(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        params = dict(params or {})
        url = f"{self.base_url}{path}"
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.get(url, params=params, headers=self._headers())
                if response.status_code == 429:
                    last_error = TronGridRateLimitError("TronGrid rate limit exceeded")
                    if attempt < self.max_retries:
                        await asyncio.sleep(1.0 * (2 ** attempt))
                        continue
                    raise last_error
                if response.status_code >= 500:
                    last_error = TronGridError(f"TronGrid server error: {response.status_code}")
                    if attempt < self.max_retries:
                        await asyncio.sleep(0.5 * (2 ** attempt))
                        continue
                    raise last_error
                if response.status_code >= 400:
                    raise TronGridError(f"TronGrid request failed: {response.status_code}")
                try:
                    data = response.json()
                except ValueError as exc:
                    raise TronGridError("TronGrid returned invalid JSON") from exc
                if not isinstance(data, dict):
                    raise TronGridError("TronGrid returned a non-object response")
                if data.get("success") is False:
                    raise TronGridError(f"TronGrid API error: {data.get('error') or data.get('message')}")
                return data
            except httpx.TimeoutException as exc:
                last_error = TronGridError("TronGrid request timed out")
                if attempt < self.max_retries:
                    await asyncio.sleep(0.5 * (2 ** attempt))
                    continue
                raise last_error from exc
            except httpx.HTTPError as exc:
                last_error = TronGridError("TronGrid HTTP error")
                if attempt < self.max_retries:
                    await asyncio.sleep(0.5 * (2 ** attempt))
                    continue
                raise last_error from exc
        raise TronGridError("TronGrid request failed")

    async def get_account_transactions(self, address: str, *, limit: int = 50, only_confirmed: bool = True) -> list[dict[str, Any]]:
        params = {"limit": limit, "order_by": "block_timestamp,desc"}
        if only_confirmed:
            params["only_confirmed"] = "true"
        data = await self._request(f"/v1/accounts/{address}/transactions", params)
        result = data.get("data")
        if not isinstance(result, list):
            raise TronGridError("TronGrid returned an invalid transaction list")
        return result

    async def get_trc20_transactions(self, address: str, *, contract_address: str, limit: int = 50, only_confirmed: bool = True) -> list[dict[str, Any]]:
        params = {"limit": limit, "contract_address": contract_address, "order_by": "block_timestamp,desc"}
        if only_confirmed:
            params["only_confirmed"] = "true"
        data = await self._request(f"/v1/accounts/{address}/transactions/trc20", params)
        result = data.get("data")
        if not isinstance(result, list):
            raise TronGridError("TronGrid returned an invalid TRC20 transaction list")
        return result