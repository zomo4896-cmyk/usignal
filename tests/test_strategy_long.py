from decimal import Decimal
from random import Random
from types import SimpleNamespace

from app.signals.models import MarketContext
from app.signals.strategies import EmaRsiVolumeBreakoutStrategy
from tests.strategy_fixtures import candles_from_values


def test_strategy_generates_long_signal() -> None:
    strategy = EmaRsiVolumeBreakoutStrategy(_settings())
    rows = _find_values()
    signal = strategy.evaluate(
        "BTCUSDT",
        "15m",
        candles_from_values(rows),
        MarketContext(Decimal("80"), Decimal("75"), Decimal("60")),
    )
    assert signal is not None
    assert signal.direction == "LONG"
    assert Decimal("50") <= signal.indicators.rsi14 <= Decimal("70")


def _settings():
    return SimpleNamespace(
        volume_multiplier=1.2,
        stop_atr_multiplier=2.0,
        tp1_atr_multiplier=2.0,
        tp2_atr_multiplier=3.5,
        tp3_atr_multiplier=5.0,
        default_account_risk_pct=0.5,
        max_risk_pct_per_signal=1.0,
        fractional_kelly_multiplier=0.25,
    )


def _find_values() -> list[float]:
    rng = Random(2)
    strategy = EmaRsiVolumeBreakoutStrategy(_settings())
    for _ in range(1000):
        values: list[float] = []
        price = 100.0
        drift = rng.uniform(0.00, 0.12)
        for _idx in range(129):
            price += drift + rng.uniform(-0.8, 0.8)
            values.append(price)
        values.append(max(values[-20:]) + 1.2)
        signal = strategy.evaluate(
            "BTCUSDT",
            "15m",
            candles_from_values(values),
            MarketContext(Decimal("80"), Decimal("75"), Decimal("60")),
        )
        if signal and signal.direction == "LONG":
            return values
    raise AssertionError("no deterministic long fixture found")
