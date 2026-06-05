from decimal import Decimal
from types import SimpleNamespace

from app.signals.risk import calculate_risk
from tests.utils import candle, indicators


def test_risk_model_long_levels() -> None:
    settings = SimpleNamespace(
        stop_atr_multiplier=2.0,
        tp1_atr_multiplier=2.0,
        tp2_atr_multiplier=3.5,
        tp3_atr_multiplier=5.0,
        default_account_risk_pct=0.5,
        max_risk_pct_per_signal=1.0,
    )
    context = SimpleNamespace(liquidity_score=Decimal("80"), regime_score=Decimal("75"))
    risk = calculate_risk(candle(close="100"), "LONG", indicators(atr="2"), context, settings)
    assert risk.stop_loss == Decimal("96.0")
    assert risk.take_profit_2 == Decimal("107.0")
    assert risk.risk_reward_2 == Decimal("1.75")
