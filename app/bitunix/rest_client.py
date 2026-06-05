import asyncio
import logging
from typing import Any

import httpx

from app.bitunix.mapper import map_trading_pair
from app.bitunix.schemas import TradingPair

logger = logging.getLogger(__name__)


class BitunixRestClient:
    def __init__(self, base_url: str, timeout: float = 15.0, min_interval: float = 0.2) -> None:
        self._base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(base_url=self._base_url, timeout=timeout)
        self._min_interval = min_interval
        self._lock = asyncio.Lock()
        self._last_request = 0.0

    async def close(self) -> None:
        await self._client.aclose()

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        async with self._lock:
            loop = asyncio.get_running_loop()
            elapsed = loop.time() - self._last_request
            if elapsed < self._min_interval:
                await asyncio.sleep(self._min_interval - elapsed)
            response = await self._client.get(path, params=params)
            self._last_request = loop.time()
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Bitunix response is not an object")
        return data

    async def get_trading_pairs(self) -> list[TradingPair]:
        payload = await self._get("/api/v1/futures/market/trading_pairs")
        raw_data = payload.get("data") or []
        if isinstance(raw_data, dict):
            raw_data = raw_data.get("list") or raw_data.get("data") or []
        if not isinstance(raw_data, list):
            return []
        pairs = [map_trading_pair(item) for item in raw_data if isinstance(item, dict)]
        return [pair for pair in pairs if pair is not None]

    async def get_tickers(self) -> dict[str, Any]:
        return await self._get("/api/v1/futures/market/tickers")

    async def get_klines(
        self, symbol: str, timeframe: str, limit: int = 200
    ) -> list[dict[str, Any]]:
        payload = await self._get(
            "/api/v1/futures/market/kline",
            {"symbol": symbol.upper(), "interval": timeframe, "limit": limit},
        )
        raw_data = payload.get("data") or []
        if isinstance(raw_data, dict):
            raw_data = raw_data.get("list") or raw_data.get("data") or []
        if not isinstance(raw_data, list):
            logger.warning(
                "unexpected kline payload", extra={"symbol": symbol, "timeframe": timeframe}
            )
            return []
        return [item for item in raw_data if isinstance(item, dict)]
