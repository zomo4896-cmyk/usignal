from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db_session, require_admin_api_key
from app.db.models import Candle

router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_admin_api_key)])


@router.get("/candles")
async def candles(
    symbol: str,
    timeframe: str,
    limit: int = Query(default=100, ge=1, le=1000),
    session: AsyncSession = Depends(get_db_session),
) -> list[dict[str, object]]:
    rows = (
        await session.scalars(
            select(Candle)
            .where(Candle.symbol == symbol.upper(), Candle.timeframe == timeframe)
            .order_by(Candle.open_time.desc())
            .limit(limit)
        )
    ).all()
    return [
        {
            "symbol": row.symbol,
            "timeframe": row.timeframe,
            "open_time": row.open_time.isoformat(),
            "close_time": row.close_time.isoformat() if row.close_time else None,
            "open": _s(row.open),
            "high": _s(row.high),
            "low": _s(row.low),
            "close": _s(row.close),
            "base_volume": _s(row.base_volume),
            "quote_volume": _s(row.quote_volume),
            "is_closed": row.is_closed,
        }
        for row in rows
    ]


def _s(value: Decimal | None) -> str | None:
    return str(value.normalize()) if value is not None else None
