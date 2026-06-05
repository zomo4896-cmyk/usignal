from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.routes_status import router


def test_admin_api_requires_key() -> None:
    app = FastAPI()
    app.state.settings = type(
        "Settings",
        (),
        {"admin_api_key": SecretStr("secret"), "safe_config": lambda self: {"ok": True}},
    )()
    app.include_router(router)
    with TestClient(app) as client:
        assert client.get("/api/v1/config").status_code == 401
        assert (
            client.get("/api/v1/config", headers={"X-Admin-API-Key": "secret"}).status_code == 200
        )
