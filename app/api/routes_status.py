from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db_session, require_admin_api_key
from app.db.models import Candle, Signal, SymbolUniverse

router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_admin_api_key)])


@router.get("/status")
async def status(
    request: Request, session: AsyncSession = Depends(get_db_session)
) -> dict[str, object]:
    settings = request.app.state.settings
    active = await session.scalar(
        select(func.count()).select_from(SymbolUniverse).where(SymbolUniverse.is_active)
    )
    ignored = await session.scalar(
        select(func.count()).select_from(SymbolUniverse).where(~SymbolUniverse.is_active)
    )
    last_candle = await session.scalar(select(func.max(Candle.open_time)))
    last_signal = await session.scalar(select(func.max(Signal.created_at)))
    health = request.app.state.health_service.collector
    return {
        "app_env": settings.app_env,
        "approved_symbols": len(settings.approved_signal_symbols),
        "active_symbols": active or 0,
        "ignored_symbols": ignored or 0,
        "timeframes": settings.timeframes,
        "active_subscriptions": health.active_subscriptions,
        "last_ws_message_at": health.last_message_at.isoformat()
        if health.last_message_at
        else None,
        "last_candle_timestamp": last_candle.isoformat() if last_candle else None,
        "last_signal_timestamp": last_signal.isoformat() if last_signal else None,
        "warmup_status": "degraded" if health.degraded_reasons else "ok",
        "degraded_reasons": health.degraded_reasons,
    }


@router.get("/config")
async def config(request: Request) -> dict[str, object]:
    return request.app.state.settings.safe_config()
