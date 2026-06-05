from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Base, Trade
from app.services.trade_summary import (
    format_daily_trade_summary,
    format_weekly_trade_summary,
    generate_daily_trade_summary,
    generate_weekly_trade_summary,
)


async def test_daily_trade_summary_lists_individual_results_and_win_rate() -> None:
    engine, session_factory = await _db()
    try:
        async with session_factory() as session:
            session.add_all(
                [
                    _trade(
                        trade_id=1,
                        symbol="BTCUSDT",
                        status="tp3_hit",
                        result="win",
                        closed_at=datetime(2026, 6, 5, 2, 0, tzinfo=UTC),
                        latest_price="70796.00",
                    ),
                    _trade(
                        trade_id=2,
                        symbol="ETHUSDT",
                        status="sl_hit",
                        result="loss",
                        closed_at=datetime(2026, 6, 5, 3, 0, tzinfo=UTC),
                        latest_price="3420.00",
                    ),
                    _trade(
                        trade_id=3,
                        symbol="SOLUSDT",
                        status="closed",
                        result="breakeven",
                        closed_at=datetime(2026, 6, 5, 4, 0, tzinfo=UTC),
                        latest_price="160.00",
                    ),
                ]
            )
            await session.flush()

            summary = await generate_daily_trade_summary(
                session, target_date=datetime(2026, 6, 5, tzinfo=UTC).date()
            )
            message = format_daily_trade_summary(summary)

            assert summary.wins == 1
            assert summary.losses == 1
            assert summary.breakevens == 1
            assert summary.win_rate == Decimal("0.5")
            assert "#1 BTCUSDT LONG" in message
            assert "Result: WIN" in message
            assert "#2 ETHUSDT LONG" in message
            assert "Result: LOSS" in message
            assert "#3 SOLUSDT LONG" in message
            assert "Result: BREAKEVEN" in message
            assert "Win Rate: 50.0%" in message
    finally:
        await engine.dispose()


async def test_weekly_trade_summary_rolls_up_daily_results() -> None:
    engine, session_factory = await _db()
    try:
        async with session_factory() as session:
            session.add_all(
                [
                    _trade(
                        trade_id=1,
                        status="tp3_hit",
                        result="win",
                        closed_at=datetime(2026, 6, 1, 2, 0, tzinfo=UTC),
                    ),
                    _trade(
                        trade_id=2,
                        status="sl_hit",
                        result="loss",
                        closed_at=datetime(2026, 6, 2, 2, 0, tzinfo=UTC),
                    ),
                    _trade(
                        trade_id=3,
                        status="tp3_hit",
                        result="win",
                        closed_at=datetime(2026, 6, 2, 3, 0, tzinfo=UTC),
                    ),
                ]
            )
            await session.flush()

            summary = await generate_weekly_trade_summary(
                session, week_start=datetime(2026, 6, 1, tzinfo=UTC).date()
            )
            message = format_weekly_trade_summary(summary)

            assert summary.wins == 2
            assert summary.losses == 1
            assert summary.win_rate == Decimal("0.6666666666666666666666666667")
            assert "2026-06-01: 1W / 0L / 0BE - 100.0%" in message
            assert "2026-06-02: 1W / 1L / 0BE - 50.0%" in message
            assert "Weekly Win Rate: 66.7%" in message
    finally:
        await engine.dispose()


async def _db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


def _trade(
    *,
    trade_id: int,
    symbol: str = "BTCUSDT",
    status: str,
    result: str,
    closed_at: datetime,
    latest_price: str = "70796.00",
) -> Trade:
    return Trade(
        id=trade_id,
        user_id=1,
        account_id=1,
        signal_id=trade_id,
        symbol=symbol,
        side="LONG",
        entry_price=Decimal("68120.50"),
        stop_loss=Decimal("67450.30"),
        tp1=Decimal("69010.10"),
        tp2=Decimal("69940.80"),
        tp3=Decimal("70796.00"),
        leverage=10,
        position_size_after_leverage=Decimal("100.00"),
        margin_used=Decimal("10.00"),
        status=status,
        result=result,
        closed_at=closed_at,
        last_checked_price=Decimal(latest_price),
    )
