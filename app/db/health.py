from time import perf_counter
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.config import get_settings
from app.db.session import create_engine


def _sanitize_error(exc: Exception) -> str:
    message = str(exc)
    try:
        settings = get_settings()
    except Exception:
        return message

    password = settings.postgres_password.get_secret_value()
    if password:
        message = message.replace(password, "***")
    return message


async def check_database_health(engine: AsyncEngine | None = None) -> dict[str, Any]:
    owns_engine = engine is None
    target = engine or create_engine(get_settings())
    started = perf_counter()
    try:
        async with target.connect() as conn:
            await conn.execute(text("SELECT 1"))
        latency_ms = round((perf_counter() - started) * 1000, 2)
        return {"status": "healthy", "latency_ms": latency_ms}
    except Exception as exc:
        latency_ms = round((perf_counter() - started) * 1000, 2)
        return {
            "status": "unhealthy",
            "latency_ms": latency_ms,
            "error": _sanitize_error(exc),
        }
    finally:
        if owns_engine:
            await target.dispose()
