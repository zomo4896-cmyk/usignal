from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Signal, SignalStatus


async def duplicate_status(
    session: AsyncSession,
    symbol: str,
    timeframe: str,
    strategy: str,
    direction: str,
    cooldown_minutes: int,
    min_goss_improvement: int,
    min_price_move_atr_multiple: float,
    current_goss: int,
    current_entry: Decimal,
    current_atr: Decimal,
) -> str | None:
    cutoff = datetime.now(UTC) - timedelta(minutes=cooldown_minutes)
    stmt = (
        select(Signal)
        .where(
            Signal.symbol == symbol,
            Signal.timeframe == timeframe,
            Signal.strategy == strategy,
            Signal.direction == direction,
            Signal.status.in_([SignalStatus.SENT.value, SignalStatus.NEW.value]),
            Signal.created_at >= cutoff,
        )
        .order_by(Signal.created_at.desc())
        .limit(1)
    )
    previous = await session.scalar(stmt)
    if previous is None:
        return None
    if current_goss >= previous.game_optimal_score + min_goss_improvement:
        return None
    price_move = abs(current_entry - previous.entry_price)
    if current_atr and price_move >= current_atr * Decimal(str(min_price_move_atr_multiple)):
        return None
    return SignalStatus.SUPPRESSED_DUPLICATE.value
