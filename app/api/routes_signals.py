from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db_session, require_admin_api_key
from app.db.models import Signal
from app.indicators.models import IndicatorSet
from app.signals.models import RiskModelResult, ScoreResult, SignalCandidate
from app.telegram.formatter import format_test_signal_message

router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_admin_api_key)])


@router.get("/signals")
async def signals(
    symbol: str | None = None,
    timeframe: str | None = None,
    direction: str | None = None,
    min_confidence: int | None = None,
    min_goss: int | None = None,
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    session: AsyncSession = Depends(get_db_session),
) -> list[dict[str, object]]:
    stmt = select(Signal).order_by(Signal.created_at.desc()).limit(limit)
    if symbol:
        stmt = stmt.where(Signal.symbol == symbol.upper())
    if timeframe:
        stmt = stmt.where(Signal.timeframe == timeframe)
    if direction:
        stmt = stmt.where(Signal.direction == direction.upper())
    if min_confidence is not None:
        stmt = stmt.where(Signal.confidence_score >= min_confidence)
    if min_goss is not None:
        stmt = stmt.where(Signal.game_optimal_score >= min_goss)
    if status:
        stmt = stmt.where(Signal.status == status.upper())
    return [_row(row) for row in (await session.scalars(stmt)).all()]


@router.get("/signals/{signal_id}")
async def signal_by_id(
    signal_id: int, session: AsyncSession = Depends(get_db_session)
) -> dict[str, object]:
    row = await session.get(Signal, signal_id)
    if not row:
        raise HTTPException(status_code=404, detail="Signal not found")
    return _row(row) | {
        "payload": row.payload,
        "indicators": row.indicators,
        "scoring_breakdown": row.scoring_breakdown,
    }


@router.post("/signals/test")
async def test_signal(request: Request) -> dict[str, object]:
    message_id = await request.app.state.telegram_client.send_message(
        format_test_signal_message()
    )
    return {
        "ok": True,
        "telegram_message_id": message_id,
        "dry_run": request.app.state.settings.telegram_dry_run,
    }


@router.post("/telegram/test")
async def test_telegram(request: Request) -> dict[str, object]:
    message_id = await request.app.state.telegram_client.send_message(
        "<b>Bitunix curated signal bot health check</b>\n"
        "Signal-only Telegram delivery is configured."
    )
    return {
        "ok": True,
        "telegram_message_id": message_id,
        "dry_run": request.app.state.settings.telegram_dry_run,
    }


def _row(row: Signal) -> dict[str, object]:
    return {
        "id": row.id,
        "symbol": row.symbol,
        "timeframe": row.timeframe,
        "strategy": row.strategy,
        "direction": row.direction,
        "entry_price": str(row.entry_price),
        "stop_loss": str(row.stop_loss),
        "take_profit_1": str(row.take_profit_1),
        "take_profit_2": str(row.take_profit_2),
        "take_profit_3": str(row.take_profit_3) if row.take_profit_3 is not None else None,
        "confidence_score": row.confidence_score,
        "confidence_label": row.confidence_label,
        "game_optimal_score": row.game_optimal_score,
        "game_optimal_label": row.game_optimal_label,
        "expected_value_r": str(row.expected_value_r),
        "status": row.status,
        "created_at": row.created_at.isoformat(),
        "sent_at": row.sent_at.isoformat() if row.sent_at else None,
    }


def _sample_signal() -> SignalCandidate:
    indicators = IndicatorSet(
        ema20=Decimal("68050.20"),
        ema50=Decimal("67680.40"),
        ema100=Decimal("67000"),
        prev_ema20=Decimal("67600"),
        prev_ema50=Decimal("67650"),
        rsi14=Decimal("61.8"),
        atr14=Decimal("335.1"),
        volume_ma20=Decimal("100"),
        macd=Decimal("12"),
        macd_signal=Decimal("10"),
        macd_histogram=Decimal("2"),
        bb_middle=Decimal("67500"),
        bb_upper=Decimal("69000"),
        bb_lower=Decimal("66000"),
        recent_high20=Decimal("68000"),
        recent_low20=Decimal("67000"),
        candle_body_pct=Decimal("65"),
        upper_wick_pct=Decimal("10"),
        lower_wick_pct=Decimal("25"),
        realized_volatility20=Decimal("0.02"),
        trend_slope20=Decimal("15"),
        atr_pct=Decimal("0.49"),
        volume_ratio=Decimal("1.42"),
    )
    risk = RiskModelResult(
        entry_price=Decimal("68120.50"),
        stop_loss=Decimal("67450.30"),
        take_profit_1=Decimal("69010.10"),
        take_profit_2=Decimal("69940.80"),
        take_profit_3=Decimal("70796.00"),
        invalidation_price=Decimal("67450.30"),
        risk_per_unit=Decimal("670.20"),
        reward_1_per_unit=Decimal("889.60"),
        reward_2_per_unit=Decimal("1820.30"),
        reward_3_per_unit=Decimal("2675.50"),
        risk_reward_1=Decimal("1.33"),
        risk_reward_2=Decimal("2.72"),
        risk_reward_3=Decimal("3.99"),
        suggested_risk_pct=Decimal("0.50"),
        max_risk_pct=Decimal("1.00"),
        position_size_guidance="Informational only: risk at most 0.50%.",
    )
    score = ScoreResult(
        confidence_score=78,
        confidence_label="VALID",
        game_optimal_score=74,
        game_optimal_label="VALID",
        expected_value_r=Decimal("0.42"),
        edge_estimate=Decimal("0.42"),
        estimated_win_probability=Decimal("0.58"),
        payoff_ratio=Decimal("2.55"),
        kelly_fraction=Decimal("0.05"),
        fractional_kelly=Decimal("0.0125"),
        regret_score=Decimal("22"),
        ruin_risk_score=Decimal("5"),
        volatility_penalty=Decimal("4.9"),
        liquidity_score=Decimal("80"),
        confluence_score=Decimal("78"),
        regime_score=Decimal("75"),
        breakdown={"goss": 74},
    )
    return SignalCandidate(
        "BTCUSDT",
        "15m",
        "ema-rsi-volume-breakout-v1",
        "LONG",
        datetime.now(UTC),
        indicators,
        risk,
        score,
    )
