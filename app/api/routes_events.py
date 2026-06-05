from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db_session, require_admin_api_key
from app.db.models import BotEvent

router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_admin_api_key)])


@router.get("/events")
async def events(
    severity: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    session: AsyncSession = Depends(get_db_session),
) -> list[dict[str, object]]:
    stmt = select(BotEvent).order_by(BotEvent.created_at.desc()).limit(limit)
    if severity:
        stmt = stmt.where(BotEvent.severity == severity.upper())
    return [
        {
            "id": row.id,
            "event_type": row.event_type,
            "severity": row.severity,
            "message": row.message,
            "payload": row.payload,
            "created_at": row.created_at.isoformat(),
        }
        for row in (await session.scalars(stmt)).all()
    ]
