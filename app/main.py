import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from app.api import (
    routes_candles,
    routes_events,
    routes_health,
    routes_runtime,
    routes_signals,
    routes_status,
    routes_symbols,
)
from app.bitunix.rest_client import BitunixRestClient
from app.bitunix.symbol_universe import build_symbol_universe
from app.config import get_settings
from app.db.session import create_engine, create_session_factory, wait_for_database
from app.logging_config import configure_logging
from app.marketdata.collector import MarketDataCollector
from app.marketdata.warmup import warmup_historical_candles
from app.services.health import CollectorHealth, HealthService
from app.services.learning import ensure_baseline_model
from app.services.market_data_service import MockMarketDataProvider, TickerMarketDataProvider
from app.services.trade_monitor import TradeMonitor
from app.signals.engine import SignalEngine
from app.signals.strategies import EmaRsiVolumeBreakoutStrategy
from app.telegram.client import TelegramClient
from app.telegram.commands import TelegramCommandListener
from app.telegram.formatter import format_status_message

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    engine = create_engine(settings)
    session_factory = create_session_factory(engine)
    await wait_for_database(engine)
    health = CollectorHealth()
    health_service = HealthService(engine, health)
    async with session_factory() as session:
        await ensure_baseline_model(session)
    telegram = TelegramClient(
        settings.telegram_bot_token.get_secret_value(),
        settings.telegram_chat_id,
        settings.telegram_dry_run,
    )
    rest = BitunixRestClient(settings.bitunix_rest_base_url)
    active_symbols = settings.approved_signal_symbols
    if settings.validate_symbols_on_startup:
        pairs = await rest.get_trading_pairs()
        async with session_factory() as session:
            universe = await build_symbol_universe(session, settings.approved_signal_symbols, pairs)
            await session.commit()
        active_symbols = universe.active_symbols
        health.degraded_reasons.extend(
            f"{symbol}:{reason}" for symbol, reason in universe.ignored_symbols.items()
        )
    strategy = EmaRsiVolumeBreakoutStrategy(settings)
    signal_engine = SignalEngine(settings, strategy, telegram)
    collector = MarketDataCollector(
        settings.bitunix_ws_public_url,
        active_symbols,
        settings.timeframes,
        session_factory,
        signal_engine,
        health,
    )
    market_data_provider = (
        MockMarketDataProvider()
        if settings.market_data_provider == "mock" and settings.app_env != "production"
        else TickerMarketDataProvider()
    )
    trade_monitor = TradeMonitor(
        session_factory=session_factory,
        telegram=telegram,
        market_data_provider=market_data_provider,
        interval_seconds=settings.trade_monitor_interval_seconds,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.health_service = health_service
    app.state.telegram_client = telegram
    app.state.runtime_paused = False
    app.state.active_symbols = active_symbols
    await warmup_historical_candles(
        rest,
        session_factory,
        active_symbols,
        settings.timeframes,
        health,
        settings.warmup_candle_limit,
    )
    await rest.close()
    collector_task = asyncio.create_task(collector.start(), name="bitunix-collector")
    trade_monitor_task = asyncio.create_task(trade_monitor.run(), name="trade-monitor")
    command_listener = None
    command_task = None
    if settings.telegram_enable_commands:
        command_listener = TelegramCommandListener(
            settings.telegram_bot_token.get_secret_value(),
            set(settings.admin_telegram_ids),
            telegram,
            lambda: _status_text(app),
            session_factory,
            settings.admin_session_ttl_minutes,
            settings.signal_provider,
            settings.app_env,
        )
        command_task = asyncio.create_task(command_listener.run(), name="telegram-commands")
    try:
        yield
    finally:
        await collector.stop()
        await trade_monitor.stop()
        collector_task.cancel()
        trade_monitor_task.cancel()
        if command_listener:
            await command_listener.close()
        if command_task:
            command_task.cancel()
        await telegram.close()
        await engine.dispose()


async def _status_text(app: FastAPI) -> str:
    snapshot = await app.state.health_service.snapshot(app.state.settings.telegram_dry_run)
    return format_status_message(snapshot)


app = FastAPI(title="Bitunix Curated Futures Signal Bot", version="0.1.0", lifespan=lifespan)
app.include_router(routes_health.router)
app.include_router(routes_status.router)
app.include_router(routes_symbols.router)
app.include_router(routes_candles.router)
app.include_router(routes_signals.router)
app.include_router(routes_events.router)
app.include_router(routes_runtime.router)


@app.middleware("http")
async def request_logging(request: Request, call_next):
    logger.info("request started", extra={"method": request.method, "path": request.url.path})
    response = await call_next(request)
    logger.info(
        "request finished",
        extra={
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
        },
    )
    return response
