from datetime import UTC, datetime
from decimal import Decimal

from app.db.models import Candle
from app.indicators.models import IndicatorSet


def candle(close: str = "100") -> Candle:
    c = Decimal(close)
    return Candle(
        symbol="BTCUSDT",
        timeframe="15m",
        open_time=datetime(2026, 1, 1, tzinfo=UTC),
        close_time=datetime(2026, 1, 1, 0, 15, tzinfo=UTC),
        open=c - Decimal("1"),
        high=c + Decimal("2"),
        low=c - Decimal("2"),
        close=c,
        base_volume=Decimal("200"),
        quote_volume=Decimal("20000"),
        source="test",
        is_closed=True,
    )


def indicators(atr: str = "2") -> IndicatorSet:
    return IndicatorSet(
        ema20=Decimal("101"),
        ema50=Decimal("99"),
        ema100=Decimal("95"),
        prev_ema20=Decimal("98"),
        prev_ema50=Decimal("99"),
        rsi14=Decimal("60"),
        atr14=Decimal(atr),
        volume_ma20=Decimal("100"),
        macd=Decimal("2"),
        macd_signal=Decimal("1"),
        macd_histogram=Decimal("1"),
        bb_middle=Decimal("100"),
        bb_upper=Decimal("110"),
        bb_lower=Decimal("90"),
        recent_high20=Decimal("99"),
        recent_low20=Decimal("90"),
        candle_body_pct=Decimal("50"),
        upper_wick_pct=Decimal("25"),
        lower_wick_pct=Decimal("25"),
        realized_volatility20=Decimal("0.02"),
        trend_slope20=Decimal("0.5"),
        atr_pct=Decimal("2"),
        volume_ratio=Decimal("2"),
    )
