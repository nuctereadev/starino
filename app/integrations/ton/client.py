from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


class TonCenterError(Exception):
    """Base TON Center error."""


class TonCenterRateLimitError(TonCenterError):
    """Raised when TON Center rate-limits the request."""


class TonCenterClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.base_url = settings.toncenter_api_url
        self.api_key = settings.toncenter_api_key.get_secret_value()
        self.timeout = settings.ton_request_timeout_seconds
        self.max_retries = 3

    async def _request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        params = dict(params or {})
        if self.api_key:
            params.setdefault("api_key", self.api_key)
        url = f"{self.base_url}/{method}"
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.get(url, params=params)
                if response.status_code == 429:
                    retry_after = response.headers.get("Retry-After")
                    delay = float(retry_after) if retry_after and retry_after.isdigit() else 1.0 * (2 ** attempt)
                    last_error = TonCenterRateLimitError("TON Center rate limit exceeded")
                    if attempt < self.max_retries:
                        await asyncio.sleep(min(delay, 10.0))
                        continue
                    raise last_error
                if response.status_code >= 500:
                    last_error = TonCenterError(f"TON Center server error: {response.status_code}")
                    if attempt < self.max_retries:
                        await asyncio.sleep(0.5 * (2 ** attempt))
                        continue
                    raise last_error
                if response.status_code >= 400:
                    raise TonCenterError(f"TON Center request failed: {response.status_code}")
                try:
                    data = response.json()
                except ValueError as exc:
                    raise TonCenterError("TON Center returned invalid JSON") from exc
                if not isinstance(data, dict):
                    raise TonCenterError("TON Center returned a non-object response")
                if data.get("ok") is not True:
                    error = data.get("error") or data.get("result") or "unknown error"
                    raise TonCenterError(f"TON Center API error: {error}")
                return data
            except httpx.TimeoutException as exc:
                last_error = TonCenterError("TON Center request timed out")
                if attempt < self.max_retries:
                    await asyncio.sleep(0.5 * (2 ** attempt))
                    continue
                raise last_error from exc
            except httpx.HTTPError as exc:
                last_error = TonCenterError("TON Center HTTP error")
                if attempt < self.max_retries:
                    await asyncio.sleep(0.5 * (2 ** attempt))
                    continue
                raise last_error from exc
        raise TonCenterError("TON Center request failed")

    async def get_masterchain_info(self) -> dict[str, Any]:
        return await self._request("getMasterchainInfo")

    async def get_address_information(self, address: str) -> dict[str, Any]:
        data = await self._request("getAddressInformation", {"address": address})
        result = data.get("result")
        if not isinstance(result, dict):
            raise TonCenterError("TON Center returned invalid address information")
        return result

    async def get_transactions(
        self,
        address: str,
        *,
        limit: int = 100,
        lt: int | None = None,
        hash_value: str | None = None,
        to_lt: int | None = None,
        archival: bool = False,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"address": address, "limit": limit, "archival": str(archival).lower()}
        if lt is not None:
            params["lt"] = lt
        if hash_value is not None:
            params["hash"] = hash_value
        if to_lt is not None:
            params["to_lt"] = to_lt
        data = await self._request("getTransactions", params)
        result = data.get("result")
        if not isinstance(result, list):
            raise TonCenterError("TON Center returned an invalid transaction list")
        return result
