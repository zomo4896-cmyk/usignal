from decimal import Decimal

from app.indicators.models import IndicatorSet


def regime_score(indicators: IndicatorSet) -> Decimal:
    score = Decimal("60")
    if abs(indicators.trend_slope20) > indicators.atr14 / Decimal("20"):
        score += Decimal("15")
    if indicators.atr_pct > Decimal("6"):
        score -= Decimal("20")
    if indicators.realized_volatility20 > Decimal("0.05"):
        score -= Decimal("15")
    if indicators.volume_ratio >= Decimal("1"):
        score += Decimal("5")
    return max(Decimal("0"), min(Decimal("100"), score))
