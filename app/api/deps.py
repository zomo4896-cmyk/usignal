from collections.abc import AsyncIterator

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


async def require_admin_api_key(
    settings: Settings = Depends(get_app_settings),
    x_admin_api_key: str | None = Header(default=None),
) -> None:
    expected = settings.admin_api_key.get_secret_value()
    if not x_admin_api_key or x_admin_api_key != expected:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid admin API key"
        )


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.session_factory() as session:
        yield session
