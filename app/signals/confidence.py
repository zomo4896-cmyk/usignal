from decimal import Decimal

from app.indicators.models import IndicatorSet
from app.signals.models import MarketContext


def confidence_score(
    direction: str, indicators: IndicatorSet, context: MarketContext
) -> tuple[int, str, Decimal]:
    score = Decimal("0")
    trend_ok = (
        indicators.ema20 > indicators.ema50
        if direction == "LONG"
        else indicators.ema20 < indicators.ema50
    )
    score += Decimal("25") if trend_ok else Decimal("5")
    rsi_target = Decimal("60") if direction == "LONG" else Decimal("40")
    score += max(Decimal("0"), Decimal("20") - abs(indicators.rsi14 - rsi_target))
    score += min(Decimal("20"), indicators.volume_ratio * Decimal("10"))
    breakout = Decimal("15") if _breakout_ok(direction, indicators) else Decimal("5")
    score += breakout
    score += min(Decimal("10"), context.liquidity_score / Decimal("10"))
    score += min(Decimal("10"), context.regime_score / Decimal("10"))
    final = int(max(0, min(100, score)))
    return final, _label(final), score


def _breakout_ok(direction: str, indicators: IndicatorSet) -> bool:
    if direction == "LONG":
        return indicators.ema20 > indicators.ema50 and indicators.trend_slope20 > 0
    return indicators.ema20 < indicators.ema50 and indicators.trend_slope20 < 0


def _label(score: int) -> str:
    if score >= 80:
        return "STRONG"
    if score >= 65:
        return "VALID"
    if score >= 50:
        return "WEAK"
    return "LOW"
