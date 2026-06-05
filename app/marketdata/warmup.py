import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bitunix.mapper import map_rest_kline
from app.bitunix.rest_client import BitunixRestClient
from app.marketdata.candle_store import upsert_candle
from app.services.health import CollectorHealth

logger = logging.getLogger(__name__)


async def warmup_historical_candles(
    rest: BitunixRestClient,
    session_factory: async_sessionmaker[AsyncSession],
    symbols: list[str],
    timeframes: list[str],
    health: CollectorHealth,
    limit: int = 200,
) -> None:
    for symbol in symbols:
        for timeframe in timeframes:
            try:
                rows = await rest.get_klines(symbol, timeframe, limit)
                async with session_factory() as session:
                    for row in rows:
                        await upsert_candle(session, map_rest_kline(symbol, timeframe, row))
                    await session.commit()
                logger.info(
                    "warmup stored candles",
                    extra={"symbol": symbol, "timeframe": timeframe, "count": len(rows)},
                )
            except Exception as exc:
                reason = f"warmup failed for {symbol} {timeframe}: {exc}"
                health.degraded_reasons.append(reason)
                logger.exception(reason)
