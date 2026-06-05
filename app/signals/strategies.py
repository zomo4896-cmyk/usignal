from decimal import Decimal

from app.config import Settings
from app.db.models import Candle
from app.indicators.calculations import build_indicators
from app.signals.confidence import confidence_score
from app.signals.game_optimal import calculate_goss
from app.signals.models import MarketContext, SignalCandidate
from app.signals.risk import calculate_risk
from app.signals.strategy_base import Strategy


class EmaRsiVolumeBreakoutStrategy(Strategy):
    name = "ema-rsi-volume-breakout-v1"
    required_candles = 120

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def evaluate(
        self, symbol: str, timeframe: str, candles: list[Candle], market_context: MarketContext
    ) -> SignalCandidate | None:
        if len(candles) < self.required_candles:
            return None
        indicators = build_indicators(candles)
        if indicators is None:
            return None
        latest = candles[-1]
        direction = self._direction(latest, candles, indicators)
        if direction is None:
            return None
        risk = calculate_risk(latest, direction, indicators, market_context, self.settings)
        confidence = confidence_score(direction, indicators, market_context)
        score = calculate_goss(
            direction, indicators, risk, market_context, confidence, self.settings
        )
        return SignalCandidate(
            symbol=symbol,
            timeframe=timeframe,
            strategy=self.name,
            direction=direction,
            candle_open_time=latest.open_time,
            indicators=indicators,
            risk=risk,
            score=score,
        )

    def _direction(self, latest: Candle, candles: list[Candle], indicators) -> str | None:
        volume_ok = (latest.base_volume or Decimal("0")) >= indicators.volume_ma20 * Decimal(
            str(self.settings.volume_multiplier)
        )
        if not volume_ok:
            return None
        long_cross = (
            indicators.prev_ema20 <= indicators.prev_ema50 and indicators.ema20 > indicators.ema50
        )
        short_cross = (
            indicators.prev_ema20 >= indicators.prev_ema50 and indicators.ema20 < indicators.ema50
        )
        long_recent_cross = long_cross or self._crossed(candles, "LONG")
        short_recent_cross = short_cross or self._crossed(candles, "SHORT")
        if (
            indicators.ema20 > indicators.ema50
            and latest.close > indicators.ema20
            and (long_recent_cross or latest.close > indicators.recent_high20)
            and Decimal("50") <= indicators.rsi14 <= Decimal("70")
        ):
            return "LONG"
        if (
            indicators.ema20 < indicators.ema50
            and latest.close < indicators.ema20
            and (short_recent_cross or latest.close < indicators.recent_low20)
            and Decimal("30") <= indicators.rsi14 <= Decimal("50")
        ):
            return "SHORT"
        return None

    def _crossed(self, candles: list[Candle], direction: str) -> bool:
        from app.indicators.calculations import ema

        closes = [candle.close for candle in candles]
        ema20 = ema(closes, 20)
        ema50 = ema(closes, 50)
        for idx in range(len(candles) - 3, len(candles)):
            if idx <= 0 or ema20[idx] is None or ema50[idx] is None:
                continue
            prev20, prev50 = ema20[idx - 1], ema50[idx - 1]
            if prev20 is None or prev50 is None:
                continue
            if direction == "LONG" and prev20 <= prev50 and ema20[idx] > ema50[idx]:
                return True
            if direction == "SHORT" and prev20 >= prev50 and ema20[idx] < ema50[idx]:
                return True
        return False
