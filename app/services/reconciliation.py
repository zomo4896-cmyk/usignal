import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Candle, Signal, SignalOutcome, SignalResult, SignalStatus
from app.utils.time import utc_now

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ReconciliationStats:
    checked: int
    updated: int
    open: int
    expired: int
    wins: int
    losses: int


async def reconcile_signals(
    session: AsyncSession,
    *,
    target_date: date | None = None,
    symbol: str | None = None,
    dry_run: bool = False,
) -> ReconciliationStats:
    signals = await _signals_to_reconcile(session, target_date, symbol)
    stats = {"checked": 0, "updated": 0, "open": 0, "expired": 0, "wins": 0, "losses": 0}
    for signal in signals:
        result = await reconcile_signal(session, signal)
        stats["checked"] += 1
        if result.outcome == SignalOutcome.OPEN.value:
            stats["open"] += 1
        elif result.outcome == SignalOutcome.EXPIRED.value:
            stats["expired"] += 1
        elif result.outcome == SignalOutcome.WIN.value:
            stats["wins"] += 1
        elif result.outcome == SignalOutcome.LOSS.value:
            stats["losses"] += 1

        if not dry_run:
            await _save_result(session, signal, result)
            stats["updated"] += 1
            logger.info(
                "reconciliation result",
                extra={
                    "signal_id": signal.id,
                    "symbol": signal.symbol,
                    "outcome": result.outcome,
                    "r_multiple": str(result.r_multiple),
                },
            )
    if not dry_run:
        await session.commit()
    return ReconciliationStats(**stats)


async def reconcile_signal(session: AsyncSession, signal: Signal) -> SignalResult:
    candles = await _candles_for_signal(session, signal)
    if not candles:
        return _result(signal, SignalOutcome.OPEN.value, False, "missing market data")

    entry_triggered = False
    entry_time: datetime | None = None
    exit_time: datetime | None = None
    exit_price: Decimal | None = None
    outcome = SignalOutcome.OPEN.value
    notes: list[str] = []
    mfe = Decimal("0")
    mae = Decimal("0")
    risk = (
        signal.risk_per_unit if signal.risk_per_unit else abs(signal.entry_price - signal.stop_loss)
    )

    for candle in candles:
        if not entry_triggered:
            entry_triggered = _touches(candle, signal.entry_price)
            if entry_triggered:
                entry_time = candle.open_time
            elif signal.expires_at and _dt_ge(candle.open_time, signal.expires_at):
                outcome = SignalOutcome.EXPIRED.value
                exit_time = candle.open_time
                notes.append("entry not triggered before expiry")
                break
            else:
                continue

        mfe = max(mfe, _favorable_r(signal, candle, risk))
        mae = min(mae, _adverse_r(signal, candle, risk))
        hit_stop = _touches(candle, signal.stop_loss)
        hit_tp = _touches(candle, signal.take_profit_1)
        if hit_stop and hit_tp:
            outcome = SignalOutcome.LOSS.value
            exit_price = signal.stop_loss
            exit_time = candle.open_time
            notes.append("ambiguous candle: conservative stop-first rule")
            break
        if hit_stop:
            outcome = SignalOutcome.LOSS.value
            exit_price = signal.stop_loss
            exit_time = candle.open_time
            break
        if hit_tp:
            outcome = SignalOutcome.WIN.value
            exit_price = signal.take_profit_1
            exit_time = candle.open_time
            break
        if signal.expires_at and _dt_ge(candle.open_time, signal.expires_at):
            outcome = SignalOutcome.EXPIRED.value
            exit_time = candle.open_time
            exit_price = candle.close
            notes.append("expired after entry without TP/SL")
            break

    r_multiple = _r_multiple(signal, exit_price, risk) if exit_price is not None else None
    pnl_percent = _pnl_percent(signal, exit_price) if exit_price is not None else None
    return SignalResult(
        signal_id=signal.id,
        checked_at=utc_now(),
        entry_triggered=entry_triggered,
        entry_time=entry_time,
        exit_time=exit_time,
        outcome=outcome,
        exit_price=exit_price,
        r_multiple=r_multiple,
        pnl_percent=pnl_percent,
        mfe=mfe,
        mae=mae,
        fees_estimate=Decimal("0"),
        slippage_estimate=Decimal("0"),
        candles_checked=len(candles),
        reconciliation_notes="; ".join(notes) if notes else None,
    )


async def _signals_to_reconcile(
    session: AsyncSession, target_date: date | None, symbol: str | None
) -> list[Signal]:
    stmt = select(Signal).where(
        Signal.status.in_([SignalStatus.SENT.value, SignalStatus.OPEN.value])
    )
    if target_date:
        start = datetime.combine(target_date, time.min, tzinfo=UTC)
        end = datetime.combine(target_date, time.max, tzinfo=UTC)
        stmt = stmt.where(Signal.created_at >= start, Signal.created_at <= end)
    if symbol:
        stmt = stmt.where(Signal.symbol == symbol.upper())
    stmt = stmt.order_by(Signal.created_at.asc())
    return list((await session.scalars(stmt)).all())


async def _candles_for_signal(session: AsyncSession, signal: Signal) -> list[Candle]:
    stmt = (
        select(Candle)
        .where(
            Candle.symbol == signal.symbol,
            Candle.timeframe == signal.timeframe,
            Candle.open_time >= signal.candle_open_time,
        )
        .order_by(Candle.open_time.asc())
        .limit(1000)
    )
    return list((await session.scalars(stmt)).all())


async def _save_result(session: AsyncSession, signal: Signal, result: SignalResult) -> None:
    existing = await session.scalar(select(SignalResult).where(SignalResult.signal_id == signal.id))
    if existing is None:
        session.add(result)
    else:
        for column in (
            "checked_at",
            "entry_triggered",
            "entry_time",
            "exit_time",
            "outcome",
            "exit_price",
            "r_multiple",
            "pnl_percent",
            "mfe",
            "mae",
            "fees_estimate",
            "slippage_estimate",
            "candles_checked",
            "reconciliation_notes",
        ):
            setattr(existing, column, getattr(result, column))
    if result.outcome == SignalOutcome.OPEN.value:
        signal.status = SignalStatus.OPEN.value
    elif result.outcome == SignalOutcome.EXPIRED.value:
        signal.status = SignalStatus.EXPIRED.value
    else:
        signal.status = SignalStatus.CLOSED.value


def _result(signal: Signal, outcome: str, entry_triggered: bool, notes: str) -> SignalResult:
    return SignalResult(
        signal_id=signal.id,
        checked_at=utc_now(),
        entry_triggered=entry_triggered,
        outcome=outcome,
        candles_checked=0,
        reconciliation_notes=notes,
    )


def _touches(candle: Candle, price: Decimal) -> bool:
    return candle.low <= price <= candle.high


def _favorable_r(signal: Signal, candle: Candle, risk: Decimal) -> Decimal:
    if risk <= 0:
        return Decimal("0")
    move = (
        candle.high - signal.entry_price
        if signal.direction == "LONG"
        else signal.entry_price - candle.low
    )
    return move / risk


def _adverse_r(signal: Signal, candle: Candle, risk: Decimal) -> Decimal:
    if risk <= 0:
        return Decimal("0")
    move = (
        candle.low - signal.entry_price
        if signal.direction == "LONG"
        else signal.entry_price - candle.high
    )
    return move / risk


def _r_multiple(signal: Signal, exit_price: Decimal | None, risk: Decimal) -> Decimal | None:
    if exit_price is None or risk <= 0:
        return None
    move = (
        exit_price - signal.entry_price
        if signal.direction == "LONG"
        else signal.entry_price - exit_price
    )
    return move / risk


def _pnl_percent(signal: Signal, exit_price: Decimal | None) -> Decimal | None:
    if exit_price is None or signal.entry_price == 0:
        return None
    move = (
        exit_price - signal.entry_price
        if signal.direction == "LONG"
        else signal.entry_price - exit_price
    )
    return (move / signal.entry_price) * Decimal("100")


def _dt_ge(left: datetime, right: datetime) -> bool:
    if left.tzinfo is None and right.tzinfo is not None:
        right = right.replace(tzinfo=None)
    elif left.tzinfo is not None and right.tzinfo is None:
        left = left.replace(tzinfo=None)
    return left >= right
