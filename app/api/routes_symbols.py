from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db_session, require_admin_api_key
from app.db.models import SymbolUniverse

router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_admin_api_key)])


@router.get("/symbols")
async def symbols(session: AsyncSession = Depends(get_db_session)) -> dict[str, object]:
    rows = (await session.scalars(select(SymbolUniverse).order_by(SymbolUniverse.symbol))).all()
    return {
        "active": [_row(row) for row in rows if row.is_active],
        "ignored": [_row(row) for row in rows if not row.is_active],
    }


def _row(row: SymbolUniverse) -> dict[str, object]:
    return {
        "symbol": row.symbol,
        "base_asset": row.base_asset,
        "quote_asset": row.quote_asset,
        "is_supported_by_bitunix": row.is_supported_by_bitunix,
        "is_active": row.is_active,
        "symbol_status": row.symbol_status,
        "liquidity_score": str(row.liquidity_score or Decimal("0")),
        "risk_tier": row.risk_tier,
        "reason": row.reason,
    }
