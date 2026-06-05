from sqlalchemy.ext.asyncio import create_async_engine

from app.db.health import check_database_health


async def test_check_database_health_returns_structured_healthy_result() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        result = await check_database_health(engine)
    finally:
        await engine.dispose()

    assert result["status"] == "healthy"
    assert isinstance(result["latency_ms"], float)
    assert "error" not in result
