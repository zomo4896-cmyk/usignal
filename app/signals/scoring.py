from decimal import Decimal

from app.signals.models import IndicatorSnapshot


def confidence_score(direction: str, close: Decimal, snapshot: IndicatorSnapshot) -> int:
    score = 0
    if direction == "LONG":
        score += 20 if snapshot.ema20 > snapshot.ema50 else 0
        score += _rsi_score(snapshot.rsi14, Decimal("61"), Decimal("11"))
        breakout_strength = (
            (close - snapshot.recent_high20) / snapshot.atr14 if snapshot.atr14 else Decimal("0")
        )
    else:
        score += 20 if snapshot.ema20 < snapshot.ema50 else 0
        score += _rsi_score(snapshot.rsi14, Decimal("39"), Decimal("11"))
        breakout_strength = (
            (snapshot.recent_low20 - close) / snapshot.atr14 if snapshot.atr14 else Decimal("0")
        )
    score += min(20, int(snapshot.volume_ratio * Decimal("10")))
    score += max(0, min(20, int((breakout_strength + Decimal("1")) * Decimal("10"))))
    score += 20 if Decimal("0.001") <= (snapshot.atr14 / close) <= Decimal("0.08") else 8
    return max(0, min(100, score))


def _rsi_score(value: Decimal, target: Decimal, spread: Decimal) -> int:
    distance = abs(value - target)
    return max(0, 20 - int((distance / spread) * Decimal("20")))
