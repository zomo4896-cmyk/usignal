from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Trade
from app.telegram.formatter import SECTION_SEPARATOR
from app.utils.html import html_escape


@dataclass(frozen=True)
class TradeSummaryRow:
    trade_id: int | None
    symbol: str
    side: str
    status: str
    outcome: str
    entry_price: Decimal
    stop_loss: Decimal
    closed_at: datetime | None
    last_checked_price: Decimal | None


@dataclass(frozen=True)
class DailyTradeSummary:
    date: date
    trades: list[TradeSummaryRow]
    wins: int
    losses: int
    breakevens: int
    other_closed: int
    win_rate: Decimal


@dataclass(frozen=True)
class WeeklyTradeSummary:
    start_date: date
    end_date: date
    days: list[DailyTradeSummary]
    wins: int
    losses: int
    breakevens: int
    other_closed: int
    win_rate: Decimal


async def generate_daily_trade_summary(
    session: AsyncSession, *, target_date: date
) -> DailyTradeSummary:
    start, end = _date_window(target_date)
    stmt = (
        select(Trade)
        .where(Trade.closed_at >= start, Trade.closed_at < end)
        .order_by(Trade.closed_at.asc(), Trade.id.asc())
    )
    trades = list((await session.scalars(stmt)).all())
    rows = [_row(trade) for trade in trades]
    return _daily_summary(target_date, rows)


async def generate_weekly_trade_summary(
    session: AsyncSession, *, week_start: date
) -> WeeklyTradeSummary:
    days = [
        await generate_daily_trade_summary(session, target_date=week_start + timedelta(days=idx))
        for idx in range(7)
    ]
    wins = sum(day.wins for day in days)
    losses = sum(day.losses for day in days)
    breakevens = sum(day.breakevens for day in days)
    other_closed = sum(day.other_closed for day in days)
    return WeeklyTradeSummary(
        start_date=week_start,
        end_date=week_start + timedelta(days=6),
        days=days,
        wins=wins,
        losses=losses,
        breakevens=breakevens,
        other_closed=other_closed,
        win_rate=_win_rate(wins, losses),
    )


def format_daily_trade_summary(summary: DailyTradeSummary) -> str:
    lines = [
        f"<b>📊 Daily Trade Summary - {summary.date.isoformat()}</b>",
        "",
        f"Wins: {summary.wins}",
        f"Losses: {summary.losses}",
        f"Breakeven: {summary.breakevens}",
        f"Other Closed: {summary.other_closed}",
        f"Win Rate: {_format_percent(summary.win_rate)}",
        "",
        SECTION_SEPARATOR,
        "Individual Trades",
        "",
    ]
    if not summary.trades:
        lines.append("No trades closed today.")
    else:
        for trade in summary.trades:
            lines.extend(_trade_lines(trade))
    return "\n".join(lines)


def format_weekly_trade_summary(summary: WeeklyTradeSummary) -> str:
    lines = [
        f"<b>📈 Weekly Trade Summary - {summary.start_date.isoformat()} to "
        f"{summary.end_date.isoformat()}</b>",
        "",
        f"Total Wins: {summary.wins}",
        f"Total Losses: {summary.losses}",
        f"Total Breakeven: {summary.breakevens}",
        f"Other Closed: {summary.other_closed}",
        f"Weekly Win Rate: {_format_percent(summary.win_rate)}",
        "",
        SECTION_SEPARATOR,
        "Daily Breakdown",
        "",
    ]
    for day in summary.days:
        lines.append(
            f"{day.date.isoformat()}: {day.wins}W / {day.losses}L / "
            f"{day.breakevens}BE - {_format_percent(day.win_rate)}"
        )
    return "\n".join(lines)


def _daily_summary(target_date: date, rows: list[TradeSummaryRow]) -> DailyTradeSummary:
    wins = len([row for row in rows if row.outcome == "win"])
    losses = len([row for row in rows if row.outcome == "loss"])
    breakevens = len([row for row in rows if row.outcome == "breakeven"])
    other_closed = len([row for row in rows if row.outcome not in {"win", "loss", "breakeven"}])
    return DailyTradeSummary(
        date=target_date,
        trades=rows,
        wins=wins,
        losses=losses,
        breakevens=breakevens,
        other_closed=other_closed,
        win_rate=_win_rate(wins, losses),
    )


def _row(trade: Trade) -> TradeSummaryRow:
    return TradeSummaryRow(
        trade_id=trade.id,
        symbol=trade.symbol,
        side=trade.side,
        status=trade.status,
        outcome=_outcome(trade),
        entry_price=Decimal(str(trade.entry_price)),
        stop_loss=Decimal(str(trade.stop_loss)),
        closed_at=trade.closed_at,
        last_checked_price=(
            Decimal(str(trade.last_checked_price)) if trade.last_checked_price is not None else None
        ),
    )


def _outcome(trade: Trade) -> str:
    result = (trade.result or "").lower()
    if result in {"win", "loss", "breakeven"}:
        return result
    if trade.status == "sl_hit":
        return "loss"
    if trade.status == "tp3_hit":
        return "win"
    return trade.status


def _trade_lines(trade: TradeSummaryRow) -> list[str]:
    closed = trade.closed_at.isoformat() if trade.closed_at else "n/a"
    latest = _money(trade.last_checked_price) if trade.last_checked_price is not None else "n/a"
    return [
        f"#{trade.trade_id or '-'} {html_escape(trade.symbol)} {html_escape(trade.side)}",
        f"Result: {html_escape(trade.outcome.upper())}",
        f"Status: {html_escape(trade.status)}",
        f"Entry: {_money(trade.entry_price)}",
        f"Stop Loss: {_money(trade.stop_loss)}",
        f"Last Price: {latest}",
        f"Closed: {html_escape(closed)}",
        "",
    ]


def _date_window(target_date: date) -> tuple[datetime, datetime]:
    start = datetime.combine(target_date, time.min, tzinfo=UTC)
    return start, start + timedelta(days=1)


def _win_rate(wins: int, losses: int) -> Decimal:
    resolved = wins + losses
    if resolved == 0:
        return Decimal("0")
    return Decimal(wins) / Decimal(resolved)


def _format_percent(value: Decimal) -> str:
    return f"{value * Decimal('100'):.1f}%"


def _money(value: Decimal) -> str:
    return f"{Decimal(str(value)).quantize(Decimal('0.01')):f}"
