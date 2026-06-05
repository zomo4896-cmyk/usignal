from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Base, Signal, SignalStatus
from app.signals.dedupe import duplicate_status


@pytest.mark.asyncio
async def test_duplicate_suppression_allows_large_goss_improvement() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        session.add(_signal())
        await session.commit()
        duplicate = await duplicate_status(
            session, "BTCUSDT", "15m", "s", "LONG", 120, 10, 1.0, 70, 100, 2
        )
        improved = await duplicate_status(
            session, "BTCUSDT", "15m", "s", "LONG", 120, 10, 1.0, 82, 100, 2
        )
        assert duplicate == SignalStatus.SUPPRESSED_DUPLICATE.value
        assert improved is None
    await engine.dispose()


def _signal() -> Signal:
    return Signal(
        symbol="BTCUSDT",
        timeframe="15m",
        strategy="s",
        direction="LONG",
        entry_price=100,
        stop_loss=96,
        take_profit_1=104,
        take_profit_2=107,
        take_profit_3=110,
        invalidation_price=96,
        risk_per_unit=4,
        reward_1_per_unit=4,
        reward_2_per_unit=7,
        reward_3_per_unit=10,
        risk_reward_1=1,
        risk_reward_2=1.75,
        risk_reward_3=2.5,
        suggested_risk_pct=0.5,
        max_risk_pct=1,
        confidence_score=70,
        confidence_label="VALID",
        game_optimal_score=70,
        game_optimal_label="VALID",
        expected_value_r=0.2,
        edge_estimate=0.2,
        estimated_win_probability=0.55,
        payoff_ratio=2,
        kelly_fraction=0.05,
        fractional_kelly=0.0125,
        regret_score=20,
        ruin_risk_score=5,
        volatility_penalty=5,
        liquidity_score=80,
        confluence_score=70,
        regime_score=75,
        payload={},
        indicators={},
        scoring_breakdown={},
        candle_open_time=datetime(2026, 1, 1, tzinfo=UTC),
        status=SignalStatus.SENT.value,
    )
