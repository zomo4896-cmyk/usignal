from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Signal, Trade, TradingAccount, User
from app.services.user_signal_service import calculate_position_size
from app.utils.time import utc_now

TERMINAL_TRADE_STATUSES = {"sl_hit", "tp3_hit", "closed", "cancelled", "expired"}


async def create_trade_from_signal(
    session: AsyncSession,
    *,
    user: User,
    account: TradingAccount,
    signal: Signal,
) -> Trade:
    position_size, margin_used = await calculate_position_size(account)
    trade = Trade(
        user_id=user.id,
        account_id=account.id,
        signal_id=signal.id,
        symbol=signal.symbol,
        side=signal.direction,
        entry_price=signal.entry_price,
        stop_loss=signal.stop_loss,
        tp1=signal.take_profit_1,
        tp2=signal.take_profit_2,
        tp3=signal.take_profit_3,
        leverage=account.leverage,
        position_size_after_leverage=position_size,
        margin_used=margin_used,
        status="active",
    )
    session.add(trade)
    await session.flush()
    return trade


async def list_active_trades(
    session: AsyncSession, *, user_id: int | None = None, account_id: int | None = None
) -> list[Trade]:
    stmt = select(Trade).where(Trade.status.in_(["pending", "active", "tp1_hit", "tp2_hit"]))
    if user_id is not None:
        stmt = stmt.where(Trade.user_id == user_id)
    if account_id is not None:
        stmt = stmt.where(Trade.account_id == account_id)
    stmt = stmt.order_by(Trade.opened_at.desc())
    return list((await session.scalars(stmt)).all())


async def get_trade(session: AsyncSession, *, user_id: int, trade_id: int) -> Trade | None:
    return await session.scalar(select(Trade).where(Trade.id == trade_id, Trade.user_id == user_id))


def check_tp_sl_hit(trade: Trade, latest_price: Decimal) -> str | None:
    side = trade.side.upper()
    if side == "LONG":
        if latest_price <= trade.stop_loss:
            return "sl_hit"
        if trade.tp3 is not None and latest_price >= trade.tp3:
            return "tp3_hit"
        if latest_price >= trade.tp2 and trade.status not in {"tp2_hit", "tp3_hit"}:
            return "tp2_hit"
        if latest_price >= trade.tp1 and trade.status == "active":
            return "tp1_hit"
        return None
    if latest_price >= trade.stop_loss:
        return "sl_hit"
    if trade.tp3 is not None and latest_price <= trade.tp3:
        return "tp3_hit"
    if latest_price <= trade.tp2 and trade.status not in {"tp2_hit", "tp3_hit"}:
        return "tp2_hit"
    if latest_price <= trade.tp1 and trade.status == "active":
        return "tp1_hit"
    return None


async def update_trade_status(
    session: AsyncSession, *, trade: Trade, status: str, latest_price: Decimal | None = None
) -> Trade:
    trade.status = status
    if latest_price is not None:
        trade.last_checked_price = latest_price
    if status in TERMINAL_TRADE_STATUSES:
        trade.closed_at = utc_now()
        trade.result = "loss" if status == "sl_hit" else "win"
        account = await session.get(TradingAccount, trade.account_id)
        if account:
            account.balance_update_required = True
    await session.flush()
    return trade


async def close_trade(
    session: AsyncSession, *, trade: Trade, status: str = "closed", result: str | None = None
) -> Trade:
    trade.status = status
    trade.result = result
    trade.closed_at = utc_now()
    account = await session.get(TradingAccount, trade.account_id)
    if account:
        account.balance_update_required = True
    await session.flush()
    return trade

