from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.bitunix.schemas import CandleData, TickerData
from app.db.models import Candle, Ticker


async def upsert_candle(session: AsyncSession, candle: CandleData) -> None:
    stmt = insert(Candle).values(**candle.__dict__)
    stmt = stmt.on_conflict_do_update(
        constraint="uq_candles_symbol_tf_open",
        set_={
            "close_time": stmt.excluded.close_time,
            "open": stmt.excluded.open,
            "high": stmt.excluded.high,
            "low": stmt.excluded.low,
            "close": stmt.excluded.close,
            "base_volume": stmt.excluded.base_volume,
            "quote_volume": stmt.excluded.quote_volume,
            "source": stmt.excluded.source,
            "is_closed": stmt.excluded.is_closed,
        },
    )
    await session.execute(stmt)


async def upsert_ticker(session: AsyncSession, ticker: TickerData) -> None:
    stmt = insert(Ticker).values(**ticker.__dict__)
    stmt = stmt.on_conflict_do_update(
        constraint="uq_tickers_symbol",
        set_={
            "last_price": stmt.excluded.last_price,
            "mark_price": stmt.excluded.mark_price,
            "high_24h": stmt.excluded.high_24h,
            "low_24h": stmt.excluded.low_24h,
            "base_volume_24h": stmt.excluded.base_volume_24h,
            "quote_volume_24h": stmt.excluded.quote_volume_24h,
            "change_24h": stmt.excluded.change_24h,
            "event_time": stmt.excluded.event_time,
        },
    )
    await session.execute(stmt)


async def get_recent_candles(
    session: AsyncSession, symbol: str, timeframe: str, limit: int = 200
) -> Sequence[Candle]:
    stmt = (
        select(Candle)
        .where(Candle.symbol == symbol.upper(), Candle.timeframe == timeframe)
        .order_by(Candle.open_time.desc())
        .limit(limit)
    )
    result = await session.scalars(stmt)
    return list(reversed(result.all()))
