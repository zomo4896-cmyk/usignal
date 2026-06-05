from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine

from app.api.routes_health import router
from app.services.health import CollectorHealth, HealthService


def test_health_returns_healthy_when_db_session_works() -> None:
    app = FastAPI()
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    app.state.health_service = HealthService(engine, CollectorHealth())
    app.state.settings = type("Settings", (), {"telegram_dry_run": True})()
    app.include_router(router)
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["db"] == "healthy"
