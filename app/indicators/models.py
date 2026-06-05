from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class IndicatorSet:
    ema20: Decimal
    ema50: Decimal
    ema100: Decimal
    prev_ema20: Decimal
    prev_ema50: Decimal
    rsi14: Decimal
    atr14: Decimal
    volume_ma20: Decimal
    macd: Decimal
    macd_signal: Decimal
    macd_histogram: Decimal
    bb_middle: Decimal
    bb_upper: Decimal
    bb_lower: Decimal
    recent_high20: Decimal
    recent_low20: Decimal
    candle_body_pct: Decimal
    upper_wick_pct: Decimal
    lower_wick_pct: Decimal
    realized_volatility20: Decimal
    trend_slope20: Decimal
    atr_pct: Decimal
    volume_ratio: Decimal

    def as_payload(self) -> dict[str, str]:
        return {key: str(value) for key, value in self.__dict__.items()}
