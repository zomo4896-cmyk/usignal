from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User, UserAccessSettings

ACCESS_MODULES = {
    "dashboard": "dashboard_access",
    "signal": "signal_access",
    "autotrade": "autotrade_access",
    "oneclick": "one_click_trade",
    "lembu": "lembu_mode_access",
    "analytics": "analytics_access",
    "game": "game_ui_access",
    "partner": "partner_portal_access",
    "admin": "admin_panel_access",
    "alerts": "telegram_alerts",
}

DEFAULT_ACCESS: dict[str, bool] = {
    "dashboard_access": False,
    "signal_access": True,
    "autotrade_access": False,
    "one_click_trade": False,
    "lembu_mode_access": False,
    "analytics_access": True,
    "game_ui_access": False,
    "partner_portal_access": False,
    "admin_panel_access": False,
    "telegram_alerts": True,
}


def access_snapshot(access: UserAccessSettings) -> dict[str, Any]:
    return {field: getattr(access, field) for field in DEFAULT_ACCESS}


async def get_or_create_access_settings(
    session: AsyncSession,
    user_id: int,
    defaults: dict[str, bool] | None = None,
) -> UserAccessSettings:
    access = await session.scalar(
        select(UserAccessSettings).where(UserAccessSettings.user_id == user_id)
    )
    if access:
        return access
    access = UserAccessSettings(user_id=user_id, **{**DEFAULT_ACCESS, **(defaults or {})})
    session.add(access)
    await session.flush()
    return access


async def set_access_module(
    session: AsyncSession,
    user: User,
    module: str,
    enabled: bool,
) -> UserAccessSettings:
    field = ACCESS_MODULES.get(module)
    if field is None:
        raise ValueError(f"Unknown access module: {module}")
    if field == "autotrade_access" and enabled and not can_enable_autotrade(user):
        raise ValueError(
            "AutoTrade requires approved status, Bitunix UID, verified API, and risk disclaimer."
        )
    access = await get_or_create_access_settings(session, user.id)
    setattr(access, field, enabled)
    await session.flush()
    return access


async def reset_access_defaults(session: AsyncSession, user_id: int) -> UserAccessSettings:
    access = await get_or_create_access_settings(session, user_id)
    for field, value in DEFAULT_ACCESS.items():
        setattr(access, field, value)
    await session.flush()
    return access


def can_enable_autotrade(user: User) -> bool:
    return (
        user.status == "approved"
        and bool(user.bitunix_uid)
        and bool(user.bitunix_api_verified)
        and bool(user.risk_disclaimer_accepted)
    )
