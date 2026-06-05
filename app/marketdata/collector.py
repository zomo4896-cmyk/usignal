import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bitunix.mapper import CHANNEL_TO_TIMEFRAME, map_kline_payload, map_ticker_payload
from app.bitunix.schemas import BitunixMessage
from app.bitunix.ws_client import BitunixWebSocketClient
from app.marketdata.candle_store import upsert_candle, upsert_ticker
from app.services.health import CollectorHealth
from app.signals.engine import SignalEngine
from app.utils.time import utc_now

logger = logging.getLogger(__name__)


class MarketDataCollector:
    def __init__(
        self,
        ws_url: str,
        symbols: list[str],
        timeframes: list[str],
        session_factory: async_sessionmaker[AsyncSession],
        signal_engine: SignalEngine,
        health: CollectorHealth,
    ) -> None:
        self._session_factory = session_factory
        self._signal_engine = signal_engine
        self._health = health
        self._ws = BitunixWebSocketClient(ws_url, symbols, timeframes, self.handle_message)

    async def start(self) -> None:
        self._health.active_subscriptions = self._ws.active_subscriptions
        await self._ws.run_forever()

    async def stop(self) -> None:
        await self._ws.stop()

    async def handle_message(self, message: BitunixMessage) -> None:
        self._health.connected = True
        self._health.last_message_at = utc_now()
        self._health.active_subscriptions = self._ws.active_subscriptions
        async with self._session_factory() as session:
            if message.channel in CHANNEL_TO_TIMEFRAME:
                candle = map_kline_payload(message.symbol, message.channel, message.data)
                await upsert_candle(session, candle)
                await session.commit()
                await self._signal_engine.evaluate_symbol_timeframe(
                    session, candle.symbol, candle.timeframe
                )
            elif message.channel == "ticker":
                await upsert_ticker(session, map_ticker_payload(message.symbol, message.data))
                await session.commit()
