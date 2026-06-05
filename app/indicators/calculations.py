from decimal import Decimal

from app.db.models import Candle
from app.indicators.models import IndicatorSet


def ema(values: list[Decimal], period: int) -> list[Decimal | None]:
    output: list[Decimal | None] = [None] * len(values)
    if len(values) < period:
        return output
    multiplier = Decimal(2) / Decimal(period + 1)
    current = sum(values[:period]) / Decimal(period)
    output[period - 1] = current
    for idx in range(period, len(values)):
        current = (values[idx] - current) * multiplier + current
        output[idx] = current
    return output


def sma(values: list[Decimal], period: int) -> list[Decimal | None]:
    output: list[Decimal | None] = [None] * len(values)
    for idx in range(period - 1, len(values)):
        output[idx] = sum(values[idx - period + 1 : idx + 1]) / Decimal(period)
    return output


def rsi(values: list[Decimal], period: int = 14) -> list[Decimal | None]:
    output: list[Decimal | None] = [None] * len(values)
    if len(values) <= period:
        return output
    gains: list[Decimal] = []
    losses: list[Decimal] = []
    for idx in range(1, period + 1):
        change = values[idx] - values[idx - 1]
        gains.append(max(change, Decimal("0")))
        losses.append(abs(min(change, Decimal("0"))))
    avg_gain = sum(gains) / Decimal(period)
    avg_loss = sum(losses) / Decimal(period)
    output[period] = _rsi_from_avgs(avg_gain, avg_loss)
    for idx in range(period + 1, len(values)):
        change = values[idx] - values[idx - 1]
        gain = max(change, Decimal("0"))
        loss = abs(min(change, Decimal("0")))
        avg_gain = ((avg_gain * Decimal(period - 1)) + gain) / Decimal(period)
        avg_loss = ((avg_loss * Decimal(period - 1)) + loss) / Decimal(period)
        output[idx] = _rsi_from_avgs(avg_gain, avg_loss)
    return output


def _rsi_from_avgs(avg_gain: Decimal, avg_loss: Decimal) -> Decimal:
    if avg_loss == 0:
        return Decimal("100")
    return Decimal("100") - (Decimal("100") / (Decimal("1") + avg_gain / avg_loss))


def atr(
    highs: list[Decimal], lows: list[Decimal], closes: list[Decimal], period: int = 14
) -> list[Decimal | None]:
    output: list[Decimal | None] = [None] * len(closes)
    if len(closes) <= period:
        return output
    trs = [
        max(
            highs[idx] - lows[idx],
            abs(highs[idx] - closes[idx - 1]),
            abs(lows[idx] - closes[idx - 1]),
        )
        for idx in range(1, len(closes))
    ]
    current = sum(trs[:period]) / Decimal(period)
    output[period] = current
    for idx in range(period + 1, len(closes)):
        current = ((current * Decimal(period - 1)) + trs[idx - 1]) / Decimal(period)
        output[idx] = current
    return output


def macd(
    values: list[Decimal],
) -> tuple[list[Decimal | None], list[Decimal | None], list[Decimal | None]]:
    ema12 = ema(values, 12)
    ema26 = ema(values, 26)
    line = [
        fast - slow if fast is not None and slow is not None else None
        for fast, slow in zip(ema12, ema26, strict=True)
    ]
    compact = [item for item in line if item is not None]
    signal_compact = ema(compact, 9)
    signal: list[Decimal | None] = [None] * len(values)
    compact_idx = 0
    for idx, item in enumerate(line):
        if item is not None:
            signal[idx] = signal_compact[compact_idx]
            compact_idx += 1
    histogram = [
        item - sig if item is not None and sig is not None else None
        for item, sig in zip(line, signal, strict=True)
    ]
    return line, signal, histogram


def bollinger(
    values: list[Decimal], period: int = 20
) -> tuple[list[Decimal | None], list[Decimal | None], list[Decimal | None]]:
    middle = sma(values, period)
    upper: list[Decimal | None] = [None] * len(values)
    lower: list[Decimal | None] = [None] * len(values)
    for idx in range(period - 1, len(values)):
        window = values[idx - period + 1 : idx + 1]
        mean = middle[idx] or Decimal("0")
        variance = sum((item - mean) ** 2 for item in window) / Decimal(period)
        std = Decimal(str(float(variance) ** 0.5))
        upper[idx] = mean + std * Decimal("2")
        lower[idx] = mean - std * Decimal("2")
    return middle, upper, lower


def build_indicators(candles: list[Candle]) -> IndicatorSet | None:
    if len(candles) < 105:
        return None
    closes = [candle.close for candle in candles]
    highs = [candle.high for candle in candles]
    lows = [candle.low for candle in candles]
    volumes = [candle.base_volume or Decimal("0") for candle in candles]
    ema20, ema50, ema100 = ema(closes, 20), ema(closes, 50), ema(closes, 100)
    rsi14, atr14, vol_ma20 = rsi(closes, 14), atr(highs, lows, closes, 14), sma(volumes, 20)
    macd_line, macd_signal, macd_hist = macd(closes)
    bb_mid, bb_upper, bb_lower = bollinger(closes, 20)
    idx = len(candles) - 1
    required = [
        ema20[idx],
        ema50[idx],
        ema100[idx],
        ema20[idx - 1],
        ema50[idx - 1],
        rsi14[idx],
        atr14[idx],
        vol_ma20[idx],
        macd_line[idx],
        macd_signal[idx],
        macd_hist[idx],
        bb_mid[idx],
        bb_upper[idx],
        bb_lower[idx],
    ]
    if any(item is None for item in required):
        return None
    latest = candles[idx]
    candle_range = max(latest.high - latest.low, Decimal("0.00000001"))
    recent = closes[idx - 20 : idx + 1]
    returns = [
        (recent[i] - recent[i - 1]) / recent[i - 1] for i in range(1, len(recent)) if recent[i - 1]
    ]
    mean_ret = sum(returns) / Decimal(len(returns)) if returns else Decimal("0")
    variance = (
        sum((item - mean_ret) ** 2 for item in returns) / Decimal(len(returns))
        if returns
        else Decimal("0")
    )
    realized_vol = Decimal(str(float(variance) ** 0.5))
    trend_slope = (closes[idx] - closes[idx - 20]) / Decimal("20")
    return IndicatorSet(
        ema20=ema20[idx],  # type: ignore[arg-type]
        ema50=ema50[idx],  # type: ignore[arg-type]
        ema100=ema100[idx],  # type: ignore[arg-type]
        prev_ema20=ema20[idx - 1],  # type: ignore[arg-type]
        prev_ema50=ema50[idx - 1],  # type: ignore[arg-type]
        rsi14=rsi14[idx],  # type: ignore[arg-type]
        atr14=atr14[idx],  # type: ignore[arg-type]
        volume_ma20=vol_ma20[idx],  # type: ignore[arg-type]
        macd=macd_line[idx],  # type: ignore[arg-type]
        macd_signal=macd_signal[idx],  # type: ignore[arg-type]
        macd_histogram=macd_hist[idx],  # type: ignore[arg-type]
        bb_middle=bb_mid[idx],  # type: ignore[arg-type]
        bb_upper=bb_upper[idx],  # type: ignore[arg-type]
        bb_lower=bb_lower[idx],  # type: ignore[arg-type]
        recent_high20=max(highs[idx - 20 : idx]),
        recent_low20=min(lows[idx - 20 : idx]),
        candle_body_pct=abs(latest.close - latest.open) / candle_range * Decimal("100"),
        upper_wick_pct=(latest.high - max(latest.open, latest.close))
        / candle_range
        * Decimal("100"),
        lower_wick_pct=(min(latest.open, latest.close) - latest.low)
        / candle_range
        * Decimal("100"),
        realized_volatility20=realized_vol,
        trend_slope20=trend_slope,
        atr_pct=(atr14[idx] or Decimal("0")) / latest.close * Decimal("100"),
        volume_ratio=volumes[idx] / (vol_ma20[idx] or Decimal("1")),
    )
