from decimal import Decimal

from app.config import Settings
from app.indicators.models import IndicatorSet
from app.signals.models import MarketContext, RiskModelResult, ScoreResult


def calculate_goss(
    direction: str,
    indicators: IndicatorSet,
    risk: RiskModelResult,
    context: MarketContext,
    confidence: tuple[int, str, Decimal],
    settings: Settings,
) -> ScoreResult:
    p = Decimal("0.50")
    p += Decimal("0.08") if _trend(direction, indicators) else Decimal("0")
    p += min(
        Decimal("0.07"),
        abs(indicators.trend_slope20) / max(indicators.atr14, Decimal("1")) * Decimal("0.07"),
    )
    p += max(
        Decimal("0"),
        Decimal("0.05")
        - abs(indicators.rsi14 - (Decimal("60") if direction == "LONG" else Decimal("40")))
        / Decimal("300"),
    )
    p += min(Decimal("0.05"), indicators.volume_ratio / Decimal("30"))
    p += Decimal("0.04") if _macd(direction, indicators) else Decimal("0")
    p += min(Decimal("0.04"), context.higher_timeframe_confirmation / Decimal("2500"))
    p -= min(Decimal("0.06"), indicators.atr_pct / Decimal("100"))
    p -= max(Decimal("0"), (Decimal("45") - context.liquidity_score) / Decimal("800"))
    p -= max(Decimal("0"), (Decimal("50") - context.regime_score) / Decimal("1000"))
    p = max(Decimal("0.35"), min(Decimal("0.72"), p))
    payoff = (
        risk.risk_reward_1 * Decimal("0.35")
        + risk.risk_reward_2 * Decimal("0.45")
        + risk.risk_reward_3 * Decimal("0.20")
    )
    ev_r = p * payoff - (Decimal("1") - p)
    kelly = ((p * payoff) - (Decimal("1") - p)) / payoff if payoff else Decimal("0")
    kelly = max(Decimal("0"), min(Decimal("0.05"), kelly))
    fractional = kelly * Decimal(str(settings.fractional_kelly_multiplier))
    regret = max(Decimal("0"), Decimal("100") - Decimal(confidence[0]))
    ruin = max(
        Decimal("0"), indicators.atr_pct * Decimal("8") - context.liquidity_score / Decimal("5")
    )
    volatility_penalty = min(Decimal("100"), indicators.atr_pct * Decimal("10"))
    confluence = confidence[2]
    ev_score = max(Decimal("0"), min(Decimal("100"), (ev_r + Decimal("0.5")) * Decimal("70")))
    kelly_score = kelly * Decimal("2000")
    payoff_score = min(Decimal("100"), payoff * Decimal("35"))
    goss_raw = (
        ev_score * Decimal("0.25")
        + kelly_score * Decimal("0.15")
        + payoff_score * Decimal("0.15")
        + confluence * Decimal("0.15")
        + context.regime_score * Decimal("0.10")
        + context.liquidity_score * Decimal("0.10")
        + (Decimal("100") - regret) * Decimal("0.05")
        + (Decimal("100") - ruin) * Decimal("0.05")
    )
    goss = int(max(0, min(100, goss_raw)))
    return ScoreResult(
        confidence_score=confidence[0],
        confidence_label=confidence[1],
        game_optimal_score=goss,
        game_optimal_label=_label(goss),
        expected_value_r=ev_r,
        edge_estimate=ev_r,
        estimated_win_probability=p,
        payoff_ratio=payoff,
        kelly_fraction=kelly,
        fractional_kelly=fractional,
        regret_score=regret,
        ruin_risk_score=ruin,
        volatility_penalty=volatility_penalty,
        liquidity_score=context.liquidity_score,
        confluence_score=confluence,
        regime_score=context.regime_score,
        breakdown={
            "p": str(p),
            "weighted_payoff_ratio": str(payoff),
            "ev_score": str(ev_score),
            "kelly_score": str(kelly_score),
            "payoff_score": str(payoff_score),
            "goss": goss,
        },
    )


def _trend(direction: str, indicators: IndicatorSet) -> bool:
    return (
        indicators.ema20 > indicators.ema50
        if direction == "LONG"
        else indicators.ema20 < indicators.ema50
    )


def _macd(direction: str, indicators: IndicatorSet) -> bool:
    return (
        indicators.macd > indicators.macd_signal
        if direction == "LONG"
        else indicators.macd < indicators.macd_signal
    )


def _label(score: int) -> str:
    if score >= 80:
        return "ELITE"
    if score >= 60:
        return "VALID"
    if score >= 45:
        return "MARGINAL"
    return "LOW"
