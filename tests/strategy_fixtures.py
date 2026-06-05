from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.db.models import Candle


def candles_from_values(values: list[float]) -> list[Candle]:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    rows: list[Candle] = []
    for idx, value in enumerate(values):
        close = Decimal(str(round(value, 4)))
        volume = Decimal("250") if idx == len(values) - 1 else Decimal("100")
        rows.append(
            Candle(
                symbol="BTCUSDT",
                timeframe="15m",
                open_time=start + timedelta(minutes=15 * idx),
                close_time=start + timedelta(minutes=15 * (idx + 1)),
                open=close,
                high=close + Decimal("0.5"),
                low=close - Decimal("0.5"),
                close=close,
                base_volume=volume,
                quote_volume=volume * close,
                source="test",
                is_closed=True,
            )
        )
    return rows
