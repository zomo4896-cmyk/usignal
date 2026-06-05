from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories import get_setting, set_setting
from app.services.access import DEFAULT_ACCESS
from app.services.audit import write_admin_audit_log
from app.services.risk import DEFAULT_MAJOR_SYMBOLS, default_risk_values

_risk_defaults = default_risk_values()
_risk_defaults["risk_per_trade_percent"] = str(_risk_defaults["risk_per_trade_percent"])
_risk_defaults["max_daily_loss_percent"] = str(_risk_defaults["max_daily_loss_percent"])

DEFAULT_SYSTEM_SETTINGS: dict[str, dict[str, Any]] = {
    "default_access": DEFAULT_ACCESS,
    "default_risk": _risk_defaults,
    "allowed_symbols": {"symbols": DEFAULT_MAJOR_SYMBOLS},
    "telegram_alerts": {"enabled": True},
    "maintenance_mode": {"enabled": False},
    "signal_delivery": {"enabled": True},
    "signal_limits": {
        "daily_signal_limit": 5,
        "one_active_trade_per_account": True,
        "signal_cooldown_minutes": 0,
    },
    "risk_limits": {
        "min_leverage": 1,
        "max_leverage": 100,
        "max_trade_amount_after_leverage": None,
        "max_margin_percent": 100,
        "min_account_balance": 1,
        "max_active_trades_per_user": 3,
        "max_active_trades_per_account": 1,
        "allow_custom_leverage": True,
    },
    "provider_modes": {"mock_signal_mode": False, "mock_market_data_mode": False},
    "support": {
        "contact_text": "Contact support if you need help with access or account setup."
    },
    "disclaimer": {
        "text": (
            "Trading involves risk. Signals are informational only and do not guarantee "
            "profit. No exchange order is placed by this bot."
        )
    },
}


async def get_admin_setting(session: AsyncSession, key: str) -> dict[str, Any]:
    return await get_setting(session, key) or DEFAULT_SYSTEM_SETTINGS.get(key, {})


async def update_admin_setting(
    session: AsyncSession,
    *,
    admin_telegram_id: int,
    admin_user_id: int | None,
    key: str,
    value: dict[str, Any],
) -> None:
    before = await get_admin_setting(session, key)
    await set_setting(session, key, value)
    await write_admin_audit_log(
        session,
        admin_telegram_id=admin_telegram_id,
        admin_user_id=admin_user_id,
        action="settings.update",
        before_value=before,
        after_value=value,
        metadata={"key": key},
    )
