from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.utils.time import utc_now


@dataclass
class CollectorHealth:
    connected: bool = False
    active_subscriptions: list[str] = field(default_factory=list)
    last_message_at: datetime | None = None
    degraded_reasons: list[str] = field(default_factory=list)


class HealthService:
    def __init__(self, engine: AsyncEngine, collector: CollectorHealth | None = None) -> None:
        self._engine = engine
        self.collector = collector or CollectorHealth()

    async def db_status(self) -> str:
        try:
            async with self._engine.connect() as conn:
                await conn.execute(text("select 1"))
            return "healthy"
        except Exception:
            return "unhealthy"

    async def snapshot(self, telegram_dry_run: bool) -> dict[str, object]:
        db = await self.db_status()
        status = (
            "healthy" if db == "healthy" and not self.collector.degraded_reasons else "degraded"
        )
        return {
            "status": status,
            "timestamp": utc_now().isoformat(),
            "db": db,
            "collector": {
                "connected": self.collector.connected,
                "active_subscriptions": self.collector.active_subscriptions,
                "last_message_at": self.collector.last_message_at.isoformat()
                if self.collector.last_message_at
                else None,
                "degraded_reasons": self.collector.degraded_reasons,
            },
            "telegram": "dry_run" if telegram_dry_run else "configured",
        }
