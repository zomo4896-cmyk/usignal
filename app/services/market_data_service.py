from abc import ABC, abstractmethod
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Ticker
from app.db.repositories import get_ticker


class MarketDataProvider(ABC):
    @abstractmethod
    async def get_latest_price(self, session: AsyncSession, symbol: str) -> Decimal | None:
        raise NotImplementedError


class TickerMarketDataProvider(MarketDataProvider):
    async def get_latest_price(self, session: AsyncSession, symbol: str) -> Decimal | None:
        ticker: Ticker | None = await get_ticker(session, symbol)
        if ticker is None:
            return None
        return ticker.mark_price or ticker.last_price


class MockMarketDataProvider(MarketDataProvider):
    def __init__(self, prices: dict[str, Decimal] | None = None) -> None:
        self._prices = prices or {}

    async def get_latest_price(self, session: AsyncSession, symbol: str) -> Decimal | None:
        configured_price = self._prices.get(symbol.upper())
        if configured_price is not None:
            return configured_price
        return await TickerMarketDataProvider().get_latest_price(session, symbol)
