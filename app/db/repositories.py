from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    AdminAuditLog,
    AppSetting,
    BalanceHistory,
    BotEvent,
    Candle,
    DailySummary,
    ModelVersion,
    Signal,
    SignalDeliveryLog,
    SignalResult,
    StrategyState,
    SymbolUniverse,
    Ticker,
    Trade,
    TradingAccount,
    User,
    UserAccessSettings,
    UserRiskSettings,
)


def _values(data: Mapping[str, Any] | object) -> dict[str, Any]:
    if isinstance(data, Mapping):
        return dict(data)
    return dict(vars(data))


async def upsert_candle(session: AsyncSession, candle: Mapping[str, Any] | object) -> None:
    stmt = insert(Candle).values(**_values(candle))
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
            "updated_at": func.now(),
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


async def recent_candles(
    session: AsyncSession, symbol: str, timeframe: str, limit: int
) -> Sequence[Candle]:
    return await get_recent_candles(session, symbol, timeframe, limit)


async def get_latest_candle_timestamp(
    session: AsyncSession, symbol: str, timeframe: str
) -> datetime | None:
    stmt = select(func.max(Candle.open_time)).where(
        Candle.symbol == symbol.upper(),
        Candle.timeframe == timeframe,
    )
    return await session.scalar(stmt)


async def upsert_ticker(session: AsyncSession, ticker: Mapping[str, Any] | object) -> None:
    stmt = insert(Ticker).values(**_values(ticker))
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
            "updated_at": func.now(),
        },
    )
    await session.execute(stmt)


async def get_ticker(session: AsyncSession, symbol: str) -> Ticker | None:
    return await session.scalar(select(Ticker).where(Ticker.symbol == symbol.upper()))


async def create_signal(session: AsyncSession, signal: Mapping[str, Any] | Signal) -> Signal:
    if isinstance(signal, Signal):
        session.add(signal)
        await session.flush()
        return signal
    instance = Signal(**_values(signal))
    session.add(instance)
    await session.flush()
    return instance


async def get_recent_signals(
    session: AsyncSession,
    symbol: str | None = None,
    timeframe: str | None = None,
    status: str | None = None,
    limit: int = 50,
) -> Sequence[Signal]:
    stmt = select(Signal)
    if symbol:
        stmt = stmt.where(Signal.symbol == symbol.upper())
    if timeframe:
        stmt = stmt.where(Signal.timeframe == timeframe)
    if status:
        stmt = stmt.where(Signal.status == status.upper())
    stmt = stmt.order_by(Signal.created_at.desc()).limit(limit)
    return (await session.scalars(stmt)).all()


async def get_signal_by_id(session: AsyncSession, signal_id: int) -> Signal | None:
    return await session.get(Signal, signal_id)


async def find_recent_duplicate_signal(
    session: AsyncSession,
    symbol: str,
    timeframe: str,
    strategy: str,
    direction: str,
    cooldown_minutes: int,
) -> Signal | None:
    cutoff = datetime.now(UTC) - timedelta(minutes=cooldown_minutes)
    stmt = (
        select(Signal)
        .where(
            Signal.symbol == symbol.upper(),
            Signal.timeframe == timeframe,
            Signal.strategy == strategy,
            Signal.direction == direction.upper(),
            Signal.created_at >= cutoff,
        )
        .order_by(Signal.created_at.desc())
        .limit(1)
    )
    return await session.scalar(stmt)


async def update_signal_status(
    session: AsyncSession,
    signal_id: int,
    status: str,
    *,
    telegram_message_id: str | None = None,
    error_message: str | None = None,
    sent_at: datetime | None = None,
) -> Signal | None:
    values: dict[str, Any] = {"status": status}
    if telegram_message_id is not None:
        values["telegram_message_id"] = telegram_message_id
    if error_message is not None:
        values["error_message"] = error_message
    if sent_at is not None:
        values["sent_at"] = sent_at
    stmt = update(Signal).where(Signal.id == signal_id).values(**values).returning(Signal)
    return await session.scalar(stmt)


async def upsert_symbol_universe_row(
    session: AsyncSession, row: Mapping[str, Any] | object
) -> None:
    stmt = insert(SymbolUniverse).values(**_values(row))
    stmt = stmt.on_conflict_do_update(
        index_elements=[SymbolUniverse.symbol],
        set_={
            "base_asset": stmt.excluded.base_asset,
            "quote_asset": stmt.excluded.quote_asset,
            "is_approved": stmt.excluded.is_approved,
            "is_supported_by_bitunix": stmt.excluded.is_supported_by_bitunix,
            "is_active": stmt.excluded.is_active,
            "symbol_status": stmt.excluded.symbol_status,
            "quote_volume_24h": stmt.excluded.quote_volume_24h,
            "base_volume_24h": stmt.excluded.base_volume_24h,
            "liquidity_score": stmt.excluded.liquidity_score,
            "risk_tier": stmt.excluded.risk_tier,
            "reason": stmt.excluded.reason,
            "updated_at": func.now(),
        },
    )
    await session.execute(stmt)


async def upsert_symbol_universe(session: AsyncSession, row: dict[str, object]) -> None:
    await upsert_symbol_universe_row(session, row)


async def get_active_symbols(session: AsyncSession) -> Sequence[SymbolUniverse]:
    stmt = (
        select(SymbolUniverse)
        .where(SymbolUniverse.is_approved.is_(True), SymbolUniverse.is_active.is_(True))
        .order_by(SymbolUniverse.symbol)
    )
    return (await session.scalars(stmt)).all()


async def get_ignored_symbols(session: AsyncSession) -> Sequence[SymbolUniverse]:
    stmt = (
        select(SymbolUniverse)
        .where(
            (SymbolUniverse.is_approved.is_(False))
            | (SymbolUniverse.is_active.is_(False))
            | (SymbolUniverse.is_supported_by_bitunix.is_(False))
        )
        .order_by(SymbolUniverse.symbol)
    )
    return (await session.scalars(stmt)).all()


async def replace_symbol_universe(
    session: AsyncSession, rows: Sequence[Mapping[str, Any] | object]
) -> None:
    await session.execute(delete(SymbolUniverse))
    for row in rows:
        session.add(SymbolUniverse(**_values(row)))


async def create_bot_event(
    session: AsyncSession,
    event_type: str,
    severity: str,
    message: str,
    payload: dict[str, Any] | None = None,
) -> BotEvent:
    event = BotEvent(event_type=event_type, severity=severity, message=message, payload=payload)
    session.add(event)
    await session.flush()
    return event


async def write_event(
    session: AsyncSession,
    event_type: str,
    severity: str,
    message: str,
    payload: dict[str, Any] | None = None,
) -> None:
    await create_bot_event(session, event_type, severity, message, payload or {})


async def get_recent_bot_events(
    session: AsyncSession,
    severity: str | None = None,
    limit: int = 100,
) -> Sequence[BotEvent]:
    stmt = select(BotEvent)
    if severity:
        stmt = stmt.where(BotEvent.severity == severity)
    stmt = stmt.order_by(BotEvent.created_at.desc()).limit(limit)
    return (await session.scalars(stmt)).all()


async def get_setting(session: AsyncSession, key: str) -> dict[str, Any] | None:
    setting = await session.get(AppSetting, key)
    return setting.value if setting else None


async def set_setting(session: AsyncSession, key: str, value: dict[str, Any]) -> None:
    stmt = insert(AppSetting).values(key=key, value=value)
    stmt = stmt.on_conflict_do_update(
        index_elements=[AppSetting.key],
        set_={"value": stmt.excluded.value, "updated_at": func.now()},
    )
    await session.execute(stmt)


async def get_strategy_state(
    session: AsyncSession, strategy: str, symbol: str, timeframe: str
) -> dict[str, Any] | None:
    stmt = select(StrategyState).where(
        StrategyState.strategy == strategy,
        StrategyState.symbol == symbol.upper(),
        StrategyState.timeframe == timeframe,
    )
    state = await session.scalar(stmt)
    return state.state if state else None


async def set_strategy_state(
    session: AsyncSession,
    strategy: str,
    symbol: str,
    timeframe: str,
    state: dict[str, Any],
) -> None:
    stmt = insert(StrategyState).values(
        strategy=strategy,
        symbol=symbol.upper(),
        timeframe=timeframe,
        state=state,
    )
    stmt = stmt.on_conflict_do_update(
        constraint="uq_strategy_state_key",
        set_={"state": stmt.excluded.state, "updated_at": func.now()},
    )
    await session.execute(stmt)


__all__ = [
    "AppSetting",
    "AdminAuditLog",
    "BalanceHistory",
    "BotEvent",
    "Candle",
    "DailySummary",
    "ModelVersion",
    "Signal",
    "SignalDeliveryLog",
    "SignalResult",
    "StrategyState",
    "SymbolUniverse",
    "Ticker",
    "Trade",
    "TradingAccount",
    "User",
    "UserAccessSettings",
    "UserRiskSettings",
    "create_bot_event",
    "create_signal",
    "find_recent_duplicate_signal",
    "get_active_symbols",
    "get_ignored_symbols",
    "get_latest_candle_timestamp",
    "get_recent_bot_events",
    "get_recent_candles",
    "get_recent_signals",
    "get_setting",
    "get_signal_by_id",
    "get_strategy_state",
    "get_ticker",
    "recent_candles",
    "replace_symbol_universe",
    "set_setting",
    "set_strategy_state",
    "update_signal_status",
    "upsert_candle",
    "upsert_symbol_universe",
    "upsert_symbol_universe_row",
    "upsert_ticker",
    "write_event",
]
