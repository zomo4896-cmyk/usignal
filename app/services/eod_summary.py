import logging
from collections import defaultdict
from datetime import UTC, date, datetime, time
from decimal import Decimal
from statistics import mean
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DailySummary, Signal, SignalOutcome, SignalResult, SignalStatus

logger = logging.getLogger(__name__)


async def generate_eod_summary(
    session: AsyncSession,
    *,
    target_date: date,
    save: bool = True,
) -> DailySummary:
    signals = await _signals_for_date(session, target_date)
    results = await _results_for_signals(session, [signal.id for signal in signals])
    result_by_signal = {result.signal_id: result for result in results}
    wins = [r for r in results if r.outcome == SignalOutcome.WIN.value]
    losses = [r for r in results if r.outcome == SignalOutcome.LOSS.value]
    breakevens = [r for r in results if r.outcome == SignalOutcome.BREAKEVEN.value]
    expired = [r for r in results if r.outcome == SignalOutcome.EXPIRED.value]
    open_results = [r for r in results if r.outcome == SignalOutcome.OPEN.value]
    resolved = len(wins) + len(losses) + len(breakevens)
    published = [
        s
        for s in signals
        if s.status in {SignalStatus.SENT.value, SignalStatus.OPEN.value, SignalStatus.CLOSED.value}
    ]
    rejected = [
        s
        for s in signals
        if s.status.startswith("SUPPRESSED") or s.status == SignalStatus.REJECTED.value
    ]
    rr_values = [Decimal(s.risk_reward_2) for s in published]
    ev_values = [Decimal(s.expected_value_r) for s in published]
    r_values = [Decimal(r.r_multiple) for r in results if r.r_multiple is not None]
    best = max(results, key=lambda r: r.r_multiple or Decimal("-999"), default=None)
    worst = min(results, key=lambda r: r.r_multiple or Decimal("999"), default=None)
    summary_json = {
        "by_symbol": _breakdown(signals, result_by_signal, "symbol"),
        "by_strategy": _breakdown(signals, result_by_signal, "strategy"),
        "by_timeframe": _breakdown(signals, result_by_signal, "timeframe"),
        "model_versions": _model_breakdown(signals, result_by_signal),
        "best_signal_id": best.signal_id if best else None,
        "worst_signal_id": worst.signal_id if worst else None,
        "observations": _observations(signals, results),
        "recommended_threshold_adjustments": _recommendations(signals, results),
    }
    summary = DailySummary(
        date=target_date,
        total_candidates=len(signals),
        published_signals=len(published),
        rejected_signals=len(rejected),
        resolved_signals=resolved,
        wins=len(wins),
        losses=len(losses),
        breakevens=len(breakevens),
        expired=len(expired),
        open_signals=len(open_results)
        + len([s for s in published if s.id not in result_by_signal]),
        win_rate=Decimal(len(wins)) / Decimal(resolved) if resolved else Decimal("0"),
        average_rr=_avg(rr_values),
        average_expected_ev=_avg(ev_values),
        realized_ev=_avg(r_values),
        total_r=sum(r_values, Decimal("0")),
        summary_json=summary_json,
    )
    if save:
        await _save_summary(session, summary)
        await session.commit()
        logger.info("EOD summary generated", extra={"date": str(target_date)})
    return summary


def format_eod_summary(summary: DailySummary) -> str:
    best = summary.summary_json.get("best_signal_id")
    worst = summary.summary_json.get("worst_signal_id")
    lines = [
        f"EOD Signal Summary - {summary.date}",
        "",
        f"Published: {summary.published_signals}",
        f"Resolved: {summary.resolved_signals}",
        f"Wins: {summary.wins}",
        f"Losses: {summary.losses}",
        f"Breakevens: {summary.breakevens}",
        f"Expired: {summary.expired}",
        f"Open: {summary.open_signals}",
        f"Win rate: {summary.win_rate * Decimal('100'):.1f}%",
        f"Avg RR: {summary.average_rr:.2f}",
        f"Realized R: {summary.total_r:+.2f}R",
        f"Expected EV avg: {summary.average_expected_ev:+.2f}R",
        "",
        f"Best signal id: {best or 'n/a'}",
        f"Worst signal id: {worst or 'n/a'}",
        "",
        "Signal only. Not financial advice. No automatic trade executed.",
    ]
    return "\n".join(lines)


async def _signals_for_date(session: AsyncSession, target_date: date) -> list[Signal]:
    start = datetime.combine(target_date, time.min, tzinfo=UTC)
    end = datetime.combine(target_date, time.max, tzinfo=UTC)
    stmt = (
        select(Signal)
        .where(Signal.created_at >= start, Signal.created_at <= end)
        .order_by(Signal.created_at.asc())
    )
    return list((await session.scalars(stmt)).all())


async def _results_for_signals(session: AsyncSession, signal_ids: list[int]) -> list[SignalResult]:
    if not signal_ids:
        return []
    stmt = select(SignalResult).where(SignalResult.signal_id.in_(signal_ids))
    return list((await session.scalars(stmt)).all())


async def _save_summary(session: AsyncSession, summary: DailySummary) -> None:
    existing = await session.scalar(select(DailySummary).where(DailySummary.date == summary.date))
    if existing is None:
        session.add(summary)
        return
    for column in (
        "generated_at",
        "total_candidates",
        "published_signals",
        "rejected_signals",
        "resolved_signals",
        "wins",
        "losses",
        "breakevens",
        "expired",
        "open_signals",
        "win_rate",
        "average_rr",
        "average_expected_ev",
        "realized_ev",
        "total_r",
        "summary_json",
    ):
        setattr(existing, column, getattr(summary, column))


def _breakdown(
    signals: list[Signal], result_by_signal: dict[int, SignalResult], attr: str
) -> dict[str, dict[str, Any]]:
    buckets: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"signals": 0, "wins": 0, "losses": 0, "total_r": "0"}
    )
    for signal in signals:
        key = str(getattr(signal, attr))
        buckets[key]["signals"] += 1
        result = result_by_signal.get(signal.id)
        if not result:
            continue
        if result.outcome == SignalOutcome.WIN.value:
            buckets[key]["wins"] += 1
        if result.outcome == SignalOutcome.LOSS.value:
            buckets[key]["losses"] += 1
        buckets[key]["total_r"] = str(
            Decimal(buckets[key]["total_r"]) + (result.r_multiple or Decimal("0"))
        )
    return dict(buckets)


def _model_breakdown(
    signals: list[Signal], result_by_signal: dict[int, SignalResult]
) -> dict[str, Any]:
    return _breakdown(signals, result_by_signal, "model_version")


def _observations(signals: list[Signal], results: list[SignalResult]) -> list[str]:
    if not signals:
        return ["No signal candidates recorded for the date."]
    if not results:
        return ["No resolved reconciliation data yet."]
    return ["Threshold recommendations are informational and not auto-applied."]


def _recommendations(signals: list[Signal], results: list[SignalResult]) -> list[str]:
    if len(results) < 10:
        return ["Sample size is too small for threshold changes."]
    losses = len([r for r in results if r.outcome == SignalOutcome.LOSS.value])
    wins = len([r for r in results if r.outcome == SignalOutcome.WIN.value])
    if losses > wins:
        return ["Consider raising MIN_QUALITY_SCORE after reviewing rejected/published mix."]
    return ["No automatic threshold change recommended."]


def _avg(values: list[Decimal]) -> Decimal:
    if not values:
        return Decimal("0")
    return Decimal(str(mean(values)))
