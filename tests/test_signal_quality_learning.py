from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Base, Candle, Signal, SignalOutcome, SignalResult, SignalStatus
from app.services.eod_summary import generate_eod_summary
from app.services.learning import extract_training_features
from app.services.reconciliation import reconcile_signal
from app.signals.confidence import confidence_score
from app.signals.game_optimal import calculate_goss
from app.signals.models import MarketContext
from app.signals.quality import QualityGate
from app.signals.risk import calculate_risk
from tests.utils import candle as one_candle
from tests.utils import indicators


async def test_quality_gate_rejects_below_threshold_signal() -> None:
    engine, session_factory = await _db()
    try:
        async with session_factory() as session:
            signal = _candidate()
            decision = await QualityGate(_settings(min_quality_score=99)).evaluate(
                session,
                signal,
                SignalStatus.NEW.value,
            )
            assert not decision.passed
            assert "quality<99" in (decision.rejection_reason or "")
    finally:
        await engine.dispose()


async def test_reconciliation_long_tp_hit() -> None:
    engine, session_factory = await _db()
    try:
        async with session_factory() as session:
            signal = _signal(direction="LONG")
            session.add(signal)
            session.add_all(
                [
                    _candle(0, high="101", low="99", close="100"),
                    _candle(1, high="105", low="100", close="104"),
                ]
            )
            await session.flush()
            result = await reconcile_signal(session, signal)
            assert result.outcome == SignalOutcome.WIN.value
            assert result.entry_triggered
            assert result.r_multiple == Decimal("2")
    finally:
        await engine.dispose()


async def test_reconciliation_short_sl_hit() -> None:
    engine, session_factory = await _db()
    try:
        async with session_factory() as session:
            signal = _signal(direction="SHORT")
            session.add(signal)
            session.add_all(
                [
                    _candle(0, high="101", low="99", close="100"),
                    _candle(1, high="102", low="99", close="101"),
                ]
            )
            await session.flush()
            result = await reconcile_signal(session, signal)
            assert result.outcome == SignalOutcome.LOSS.value
            assert result.r_multiple == Decimal("-1")
    finally:
        await engine.dispose()


async def test_reconciliation_ambiguous_candle_uses_stop_first() -> None:
    engine, session_factory = await _db()
    try:
        async with session_factory() as session:
            signal = _signal(direction="LONG")
            session.add(signal)
            session.add(_candle(1, high="105", low="98", close="100"))
            await session.flush()
            result = await reconcile_signal(session, signal)
            assert result.outcome == SignalOutcome.LOSS.value
            assert "stop-first" in (result.reconciliation_notes or "")
    finally:
        await engine.dispose()


async def test_eod_summary_uses_resolved_win_rate_only() -> None:
    engine, session_factory = await _db()
    try:
        async with session_factory() as session:
            win = _signal(signal_id=1)
            loss = _signal(signal_id=2)
            open_signal = _signal(signal_id=3)
            session.add_all([win, loss, open_signal])
            session.add_all(
                [
                    SignalResult(
                        signal_id=1,
                        outcome=SignalOutcome.WIN.value,
                        entry_triggered=True,
                        r_multiple=Decimal("2"),
                    ),
                    SignalResult(
                        signal_id=2,
                        outcome=SignalOutcome.LOSS.value,
                        entry_triggered=True,
                        r_multiple=Decimal("-1"),
                    ),
                    SignalResult(
                        signal_id=3,
                        outcome=SignalOutcome.OPEN.value,
                        entry_triggered=True,
                    ),
                ]
            )
            await session.flush()
            summary = await generate_eod_summary(
                session,
                target_date=datetime(2026, 1, 1, tzinfo=UTC).date(),
                save=False,
            )
            assert summary.resolved_signals == 2
            assert summary.open_signals == 1
            assert summary.win_rate == Decimal("0.5")
    finally:
        await engine.dispose()


def test_training_features_exclude_reconciliation_fields() -> None:
    features = extract_training_features(_signal())
    assert "r_multiple" not in features
    assert "outcome" not in features
    assert "confidence_score" in features


async def _db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


def _candidate():
    from app.signals.models import SignalCandidate

    settings = _settings()
    ind = indicators()
    context = MarketContext(Decimal("80"), Decimal("75"), Decimal("60"))
    risk = calculate_risk(one_candle("100"), "LONG", ind, context, settings)
    confidence = confidence_score("LONG", ind, context)
    score = calculate_goss("LONG", ind, risk, context, confidence, settings)
    return SignalCandidate(
        symbol="BTCUSDT",
        timeframe="15m",
        strategy="test",
        direction="LONG",
        candle_open_time=datetime(2026, 1, 1, tzinfo=UTC),
        indicators=ind,
        risk=risk,
        score=score,
    )


def _signal(signal_id: int = 1, direction: str = "LONG") -> Signal:
    entry = Decimal("100")
    stop = Decimal("98") if direction == "LONG" else Decimal("102")
    tp = Decimal("104") if direction == "LONG" else Decimal("96")
    return Signal(
        id=signal_id,
        symbol="BTCUSDT",
        timeframe="15m",
        strategy="test",
        direction=direction,
        entry_price=entry,
        stop_loss=stop,
        take_profit_1=tp,
        take_profit_2=tp,
        take_profit_3=tp,
        invalidation_price=stop,
        risk_per_unit=Decimal("2"),
        reward_1_per_unit=Decimal("4"),
        reward_2_per_unit=Decimal("4"),
        reward_3_per_unit=Decimal("4"),
        risk_reward_1=Decimal("2"),
        risk_reward_2=Decimal("2"),
        risk_reward_3=Decimal("2"),
        suggested_risk_pct=Decimal("0.5"),
        max_risk_pct=Decimal("1"),
        confidence_score=80,
        confidence_label="HIGH",
        game_optimal_score=75,
        game_optimal_label="VALID",
        expected_value_r=Decimal("0.5"),
        edge_estimate=Decimal("0.5"),
        estimated_win_probability=Decimal("0.6"),
        payoff_ratio=Decimal("2"),
        kelly_fraction=Decimal("0.05"),
        fractional_kelly=Decimal("0.01"),
        regret_score=Decimal("10"),
        ruin_risk_score=Decimal("5"),
        volatility_penalty=Decimal("2"),
        liquidity_score=Decimal("80"),
        confluence_score=Decimal("75"),
        regime_score=Decimal("70"),
        quality_score=Decimal("75"),
        min_quality_score=Decimal("60"),
        model_version="rule_goss_v1",
        payload={},
        indicators={},
        scoring_breakdown={},
        candle_open_time=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=signal_id),
        status=SignalStatus.SENT.value,
        created_at=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=signal_id),
        expires_at=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(hours=4),
    )


def _candle(idx: int, high: str, low: str, close: str) -> Candle:
    row = one_candle(close)
    row.open_time = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=idx * 15)
    row.close_time = row.open_time + timedelta(minutes=15)
    row.high = Decimal(high)
    row.low = Decimal(low)
    row.close = Decimal(close)
    return row


def _settings(**overrides):
    values = {
        "volume_multiplier": 1.2,
        "stop_atr_multiplier": 2.0,
        "tp1_atr_multiplier": 2.0,
        "tp2_atr_multiplier": 3.5,
        "tp3_atr_multiplier": 5.0,
        "default_account_risk_pct": 0.5,
        "max_risk_pct_per_signal": 1.0,
        "fractional_kelly_multiplier": 0.25,
        "min_confidence_score": 65,
        "min_game_optimal_score": 60,
        "min_quality_score": 60,
        "min_expected_value": 0,
        "min_probability_win": 0.5,
        "min_risk_reward_2": 1.5,
        "min_regime_score": 50,
        "liquidity_filter_enabled": False,
        "min_liquidity_score": 45,
        "max_daily_signals": 25,
        "max_open_signals_per_symbol": 3,
        "signal_expiry_minutes": 240,
    }
    values.update(overrides)
    return SimpleNamespace(**values)
