from decimal import Decimal

from app.indicators.calculations import atr, bollinger, ema, macd, rsi, sma


def d(value: str) -> Decimal:
    return Decimal(value)


def test_core_indicators_are_deterministic() -> None:
    values = [d(str(i)) for i in range(1, 40)]
    assert ema(values, 3)[2] == d("2")
    assert rsi(values, 14)[14] == d("100")
    assert sma(values, 5)[4] == d("3")
    line, signal, hist = macd(values)
    assert line[-1] is not None
    assert signal[-1] is not None
    assert hist[-1] is not None


def test_atr_and_bollinger() -> None:
    highs = [d("10"), d("12"), d("13"), d("14"), d("15"), d("16")]
    lows = [d("9"), d("10"), d("11"), d("12"), d("13"), d("14")]
    closes = [d("9.5"), d("11"), d("12"), d("13"), d("14"), d("15")]
    assert atr(highs, lows, closes, 3)[3].quantize(d("0.0001")) == d("2.1667")
    mid, upper, lower = bollinger([d(str(i)) for i in range(1, 30)], 20)
    assert mid[-1] is not None
    assert upper[-1] > mid[-1] > lower[-1]
