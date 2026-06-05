from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User, UserRiskSettings
from app.services.access import can_enable_autotrade

DEFAULT_MAJOR_SYMBOLS = [
    "BTC",
    "ETH",
    "SOL",
    "XRP",
    "BNB",
    "DOGE",
    "ADA",
    "SUI",
    "ONDO",
    "INJ",
    "FIL",
    "LINK",
    "XLM",
    "TON",
    "AAVE",
    "AVAX",
    "DOT",
    "UNI",
    "TRX",
    "PAXG",
    "JTO",
    "OP",
    "HBAR",
    "ARB",
    "WIF",
    "ATOM",
    "JUP",
    "LDO",
    "CRV",
    "DYDX",
    "RUNE",
]

SIGNAL_MODES = {"conservative", "balanced", "aggressive"}
TRADE_MODES = {"paper", "signal_only", "one_click_trade", "autotrade"}


def default_risk_values() -> dict[str, Any]:
    return {
        "risk_per_trade_percent": Decimal("1"),
        "max_daily_loss_percent": Decimal("5"),
        "max_open_positions": 3,
        "allowed_symbols": DEFAULT_MAJOR_SYMBOLS,
        "signal_mode": "conservative",
        "trade_mode": "paper",
    }


def risk_snapshot(risk: UserRiskSettings) -> dict[str, Any]:
    return {
        "risk_per_trade_percent": str(risk.risk_per_trade_percent),
        "max_daily_loss_percent": str(risk.max_daily_loss_percent),
        "max_open_positions": risk.max_open_positions,
        "allowed_symbols": risk.allowed_symbols,
        "signal_mode": risk.signal_mode,
        "trade_mode": risk.trade_mode,
    }


async def get_or_create_risk_settings(
    session: AsyncSession,
    user_id: int,
    defaults: dict[str, Any] | None = None,
) -> UserRiskSettings:
    risk = await session.scalar(select(UserRiskSettings).where(UserRiskSettings.user_id == user_id))
    if risk:
        return risk
    risk = UserRiskSettings(user_id=user_id, **{**default_risk_values(), **(defaults or {})})
    session.add(risk)
    await session.flush()
    return risk


async def set_risk_setting(
    session: AsyncSession,
    user: User,
    setting: str,
    value: Any,
) -> UserRiskSettings:
    risk = await get_or_create_risk_settings(session, user.id)
    if setting in {"risk_per_trade_percent", "max_daily_loss_percent"}:
        parsed = Decimal(str(value))
        if parsed < 0:
            raise ValueError("Risk values must be positive.")
        setattr(risk, setting, parsed)
    elif setting == "max_open_positions":
        parsed_int = int(value)
        if parsed_int < 0:
            raise ValueError("Max positions must be positive.")
        risk.max_open_positions = parsed_int
    elif setting == "allowed_symbols":
        symbols = [str(item).upper().strip() for item in value if str(item).strip()]
        risk.allowed_symbols = sorted(set(symbols))
    elif setting == "signal_mode":
        mode = str(value).lower()
        if mode not in SIGNAL_MODES:
            raise ValueError("Invalid signal mode.")
        risk.signal_mode = mode
    elif setting == "trade_mode":
        mode = str(value).lower()
        if mode not in TRADE_MODES:
            raise ValueError("Invalid trade mode.")
        if mode == "autotrade" and not can_enable_autotrade(user):
            raise ValueError(
                "AutoTrade requires approved status, Bitunix UID, verified API, "
                "and risk disclaimer."
            )
        risk.trade_mode = mode
    else:
        raise ValueError(f"Unknown risk setting: {setting}")
    await session.flush()
    return risk
