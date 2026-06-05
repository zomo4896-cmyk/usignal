from decimal import Decimal
from types import SimpleNamespace

from app.signals.confidence import confidence_score
from app.signals.game_optimal import calculate_goss
from app.signals.risk import calculate_risk
from tests.utils import candle, indicators


def test_game_optimal_scoring_outputs_expected_metrics() -> None:
    settings = SimpleNamespace(
        stop_atr_multiplier=2.0,
        tp1_atr_multiplier=2.0,
        tp2_atr_multiplier=3.5,
        tp3_atr_multiplier=5.0,
        default_account_risk_pct=0.5,
        max_risk_pct_per_signal=1.0,
        fractional_kelly_multiplier=0.25,
    )
    context = SimpleNamespace(
        liquidity_score=Decimal("80"),
        regime_score=Decimal("75"),
        higher_timeframe_confirmation=Decimal("60"),
    )
    ind = indicators()
    risk = calculate_risk(candle(close="100"), "LONG", ind, context, settings)
    conf = confidence_score("LONG", ind, context)
    score = calculate_goss("LONG", ind, risk, context, conf, settings)
    assert 0 <= score.game_optimal_score <= 100
    assert score.expected_value_r > 0
    assert score.fractional_kelly >= 0
    assert score.regret_score >= 0
    assert score.ruin_risk_score >= 0
