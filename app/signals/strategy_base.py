from abc import ABC, abstractmethod

from app.db.models import Candle
from app.signals.models import MarketContext, SignalCandidate


class Strategy(ABC):
    name: str
    required_candles: int

    @abstractmethod
    def evaluate(
        self, symbol: str, timeframe: str, candles: list[Candle], market_context: MarketContext
    ) -> SignalCandidate | None:
        raise NotImplementedError
