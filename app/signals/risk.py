from decimal import Decimal

from app.config import Settings
from app.db.models import Candle
from app.indicators.models import IndicatorSet
from app.signals.models import MarketContext, RiskModelResult


def calculate_risk(
    candle: Candle,
    direction: str,
    indicators: IndicatorSet,
    context: MarketContext,
    settings: Settings,
) -> RiskModelResult:
    entry = candle.close
    atr = indicators.atr14
    stop_mult = Decimal(str(settings.stop_atr_multiplier))
    tp1_mult = Decimal(str(settings.tp1_atr_multiplier))
    tp2_mult = Decimal(str(settings.tp2_atr_multiplier))
    tp3_mult = Decimal(str(settings.tp3_atr_multiplier))
    if direction == "LONG":
        stop = entry - atr * stop_mult
        tp1 = entry + atr * tp1_mult
        tp2 = entry + atr * tp2_mult
        tp3 = entry + atr * tp3_mult
    else:
        stop = entry + atr * stop_mult
        tp1 = entry - atr * tp1_mult
        tp2 = entry - atr * tp2_mult
        tp3 = entry - atr * tp3_mult
    risk = abs(entry - stop)
    reward1 = abs(tp1 - entry)
    reward2 = abs(tp2 - entry)
    reward3 = abs(tp3 - entry)
    suggested = Decimal(str(settings.default_account_risk_pct))
    if indicators.atr_pct > Decimal("4"):
        suggested *= Decimal("0.65")
    if context.liquidity_score < Decimal("45"):
        suggested *= Decimal("0.50")
    if context.regime_score < Decimal("55"):
        suggested *= Decimal("0.70")
    max_risk = Decimal(str(settings.max_risk_pct_per_signal))
    suggested = max(Decimal("0"), min(suggested, max_risk))
    risk_text = suggested.quantize(Decimal("0.01"))
    guidance = f"Informational only: risk at most {risk_text}% if you trade manually."
    return RiskModelResult(
        entry_price=entry,
        stop_loss=stop,
        take_profit_1=tp1,
        take_profit_2=tp2,
        take_profit_3=tp3,
        invalidation_price=stop,
        risk_per_unit=risk,
        reward_1_per_unit=reward1,
        reward_2_per_unit=reward2,
        reward_3_per_unit=reward3,
        risk_reward_1=reward1 / risk if risk else Decimal("0"),
        risk_reward_2=reward2 / risk if risk else Decimal("0"),
        risk_reward_3=reward3 / risk if risk else Decimal("0"),
        suggested_risk_pct=suggested,
        max_risk_pct=max_risk,
        position_size_guidance=guidance,
    )
