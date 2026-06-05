from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User, UserAccessSettings
from app.services.access import (
    access_snapshot,
    get_or_create_access_settings,
    set_access_module,
)
from app.services.audit import write_admin_audit_log
from app.services.risk import get_or_create_risk_settings

VALID_ROLES = {"user", "agent", "partner", "admin"}
VALID_STATUSES = {"pending", "approved", "rejected", "suspended", "blocked", "paused"}


def normalize_username(value: str | None) -> str | None:
    if not value:
        return None
    username = value.strip().lstrip("@").lower()
    return username or None


def user_snapshot(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "telegram_id": user.telegram_id,
        "telegram_username": user.telegram_username,
        "display_name": user.display_name,
        "phone_number": user.phone_number,
        "bitunix_uid": user.bitunix_uid,
        "bitunix_api_verified": user.bitunix_api_verified,
        "risk_disclaimer_accepted": user.risk_disclaimer_accepted,
        "role": user.role,
        "status": user.status,
        "assigned_partner_id": user.assigned_partner_id,
        "referral_code": user.referral_code,
        "approved_by": user.approved_by,
        "suspended_by": user.suspended_by,
        "subscription_expires_at": user.subscription_expires_at.isoformat()
        if user.subscription_expires_at
        else None,
        "daily_signal_count": user.daily_signal_count,
        "daily_signal_count_date": user.daily_signal_count_date.isoformat()
        if user.daily_signal_count_date
        else None,
        "last_seen_at": user.last_seen_at.isoformat() if user.last_seen_at else None,
        "notes": user.notes,
    }


async def get_user(session: AsyncSession, user_id: int) -> User | None:
    return await session.get(User, user_id)


async def get_user_by_telegram_id(session: AsyncSession, telegram_id: int) -> User | None:
    return await session.scalar(select(User).where(User.telegram_id == telegram_id))


async def get_or_create_user_from_telegram(
    session: AsyncSession,
    *,
    telegram_id: int,
    username: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
) -> tuple[User, bool]:
    user = await get_user_by_telegram_id(session, telegram_id)
    display_name = " ".join(part for part in [first_name, last_name] if part).strip() or None
    if user:
        user.telegram_username = normalize_username(username) or user.telegram_username
        user.display_name = display_name or user.display_name
        user.last_seen_at = datetime.now(UTC)
        await session.flush()
        return user, False
    user = User(
        telegram_id=telegram_id,
        telegram_username=normalize_username(username),
        display_name=display_name,
        status="pending",
        role="user",
        last_seen_at=datetime.now(UTC),
    )
    session.add(user)
    await session.flush()
    await get_or_create_access_settings(session, user.id)
    await get_or_create_risk_settings(session, user.id)
    return user, True


def is_user_active(user: User) -> bool:
    if user.status != "approved":
        return False
    return user.subscription_expires_at is None or user.subscription_expires_at > datetime.now(UTC)


def access_message(user: User) -> str:
    if user.status == "pending":
        return "Your access request is pending admin approval."
    if user.status == "rejected":
        return "Your access request was rejected."
    if user.status in {"blocked", "suspended"}:
        return "Your access has been blocked."
    if user.status == "paused":
        return "Your access is paused."
    if user.subscription_expires_at and user.subscription_expires_at <= datetime.now(UTC):
        return "Your subscription has expired."
    return ""


async def reset_daily_signal_count_if_new_day(session: AsyncSession, user: User) -> None:
    today = date.today()
    if user.daily_signal_count_date != today:
        user.daily_signal_count = 0
        user.daily_signal_count_date = today
        await session.flush()


async def increment_daily_signal_count(session: AsyncSession, user: User) -> None:
    await reset_daily_signal_count_if_new_day(session, user)
    user.daily_signal_count += 1
    await session.flush()


async def search_users(session: AsyncSession, query: str, limit: int = 10) -> list[User]:
    value = query.strip()
    if not value:
        return []
    username = normalize_username(value)
    conditions = []
    if username:
        conditions.append(func.lower(User.telegram_username) == username)
    if value.isdigit():
        numeric = int(value)
        conditions.append(User.telegram_id == numeric)
        conditions.append(User.bitunix_uid == value)
    conditions.extend(
        [
            User.phone_number == value,
            User.bitunix_uid == value,
            func.lower(User.referral_code) == value.lower(),
        ]
    )
    stmt = select(User).where(or_(*conditions)).order_by(User.created_at.desc()).limit(limit)
    return list((await session.scalars(stmt)).all())


async def list_pending_users(session: AsyncSession, limit: int = 20) -> list[User]:
    stmt = select(User).where(User.status == "pending").order_by(User.created_at.asc()).limit(limit)
    return list((await session.scalars(stmt)).all())


async def list_users(session: AsyncSession, limit: int = 20) -> list[User]:
    stmt = select(User).order_by(User.created_at.desc()).limit(limit)
    return list((await session.scalars(stmt)).all())


async def create_pending_user(
    session: AsyncSession,
    *,
    admin_telegram_id: int,
    admin_user_id: int | None,
    telegram_id: int | None = None,
    telegram_username: str | None = None,
    display_name: str | None = None,
    phone_number: str | None = None,
    bitunix_uid: str | None = None,
    assigned_partner_id: int | None = None,
    role: str = "user",
    status: str = "pending",
    notes: str | None = None,
) -> User:
    if role not in VALID_ROLES:
        raise ValueError("Invalid role.")
    if status not in VALID_STATUSES:
        raise ValueError("Invalid status.")
    user = User(
        telegram_id=telegram_id,
        telegram_username=normalize_username(telegram_username),
        display_name=_clean(display_name),
        phone_number=_clean(phone_number),
        bitunix_uid=_clean(bitunix_uid),
        assigned_partner_id=assigned_partner_id,
        role=role,
        status=status,
        notes=_clean(notes),
    )
    session.add(user)
    await session.flush()
    await get_or_create_access_settings(session, user.id)
    await get_or_create_risk_settings(session, user.id)
    await write_admin_audit_log(
        session,
        admin_telegram_id=admin_telegram_id,
        admin_user_id=admin_user_id,
        action="user.create",
        target_user_id=user.id,
        before_value=None,
        after_value=user_snapshot(user),
    )
    return user


async def create_pending_user_from_identifier(
    session: AsyncSession,
    *,
    admin_telegram_id: int,
    admin_user_id: int | None,
    identifier: str,
) -> User:
    value = identifier.strip()
    if not value:
        raise ValueError("Missing user identifier.")
    kwargs: dict[str, Any] = {}
    if value.startswith("@"):
        kwargs["telegram_username"] = value
    elif value.startswith("+"):
        kwargs["phone_number"] = value
    elif value.isdigit():
        kwargs["telegram_id"] = int(value)
        kwargs["bitunix_uid"] = value
    else:
        kwargs["bitunix_uid"] = value
    return await create_pending_user(
        session,
        admin_telegram_id=admin_telegram_id,
        admin_user_id=admin_user_id,
        **kwargs,
    )


async def set_user_role(
    session: AsyncSession,
    *,
    admin_telegram_id: int,
    admin_user_id: int | None,
    user: User,
    role: str,
) -> User:
    normalized = role.lower()
    if normalized not in VALID_ROLES:
        raise ValueError("Invalid role.")
    if user.telegram_id == admin_telegram_id and user.role == "admin" and normalized != "admin":
        raise ValueError("Admins cannot remove their own admin role.")
    before = user_snapshot(user)
    user.role = normalized
    await session.flush()
    await write_admin_audit_log(
        session,
        admin_telegram_id=admin_telegram_id,
        admin_user_id=admin_user_id,
        action="user.role.update",
        target_user_id=user.id,
        before_value=before,
        after_value=user_snapshot(user),
    )
    return user


async def assign_partner(
    session: AsyncSession,
    *,
    admin_telegram_id: int,
    admin_user_id: int | None,
    user: User,
    partner_id: int | None,
) -> User:
    if partner_id is not None:
        partner = await session.get(User, partner_id)
        if not partner or partner.role not in {"agent", "partner", "admin"}:
            raise ValueError("Assigned owner must be an agent, partner, or admin.")
    before = user_snapshot(user)
    user.assigned_partner_id = partner_id
    await session.flush()
    await write_admin_audit_log(
        session,
        admin_telegram_id=admin_telegram_id,
        admin_user_id=admin_user_id,
        action="user.partner.assign",
        target_user_id=user.id,
        before_value=before,
        after_value=user_snapshot(user),
    )
    return user


async def approve_user(
    session: AsyncSession,
    *,
    admin_telegram_id: int,
    admin_user_id: int | None,
    user: User,
) -> User:
    before = user_snapshot(user)
    user.status = "approved"
    user.approved_at = datetime.now(UTC)
    user.approved_by = admin_user_id
    access = await get_or_create_access_settings(
        session, user.id, {"dashboard_access": True, "telegram_alerts": True}
    )
    access.dashboard_access = True
    access.telegram_alerts = True
    await session.flush()
    await write_admin_audit_log(
        session,
        admin_telegram_id=admin_telegram_id,
        admin_user_id=admin_user_id,
        action="user.approve",
        target_user_id=user.id,
        before_value=before,
        after_value={**user_snapshot(user), "access": access_snapshot(access)},
    )
    return user


async def reject_user(
    session: AsyncSession,
    *,
    admin_telegram_id: int,
    admin_user_id: int | None,
    user: User,
    reason: str,
) -> User:
    before = user_snapshot(user)
    user.status = "rejected"
    await session.flush()
    await write_admin_audit_log(
        session,
        admin_telegram_id=admin_telegram_id,
        admin_user_id=admin_user_id,
        action="user.reject",
        target_user_id=user.id,
        before_value=before,
        after_value=user_snapshot(user),
        reason=reason,
    )
    return user


async def suspend_user(
    session: AsyncSession,
    *,
    admin_telegram_id: int,
    admin_user_id: int | None,
    user: User,
    reason: str,
) -> User:
    if user.telegram_id == admin_telegram_id:
        raise ValueError("Admins cannot suspend themselves.")
    before = user_snapshot(user)
    user.status = "suspended"
    user.suspended_at = datetime.now(UTC)
    user.suspended_by = admin_user_id
    access = await get_or_create_access_settings(session, user.id)
    access.dashboard_access = False
    access.autotrade_access = False
    access.one_click_trade = False
    await session.flush()
    await write_admin_audit_log(
        session,
        admin_telegram_id=admin_telegram_id,
        admin_user_id=admin_user_id,
        action="user.suspend",
        target_user_id=user.id,
        before_value=before,
        after_value={**user_snapshot(user), "access": access_snapshot(access)},
        reason=reason,
    )
    return user


async def unsuspend_user(
    session: AsyncSession,
    *,
    admin_telegram_id: int,
    admin_user_id: int | None,
    user: User,
) -> User:
    before = user_snapshot(user)
    user.status = "approved"
    access = await get_or_create_access_settings(session, user.id)
    access.dashboard_access = True
    access.telegram_alerts = True
    access.autotrade_access = False
    await session.flush()
    await write_admin_audit_log(
        session,
        admin_telegram_id=admin_telegram_id,
        admin_user_id=admin_user_id,
        action="user.unsuspend",
        target_user_id=user.id,
        before_value=before,
        after_value={**user_snapshot(user), "access": access_snapshot(access)},
    )
    return user


async def block_user(
    session: AsyncSession,
    *,
    admin_telegram_id: int,
    admin_user_id: int | None,
    user: User,
    reason: str = "Blocked by admin",
) -> User:
    if user.telegram_id == admin_telegram_id:
        raise ValueError("Admins cannot block themselves.")
    before = user_snapshot(user)
    user.status = "blocked"
    access = await get_or_create_access_settings(session, user.id)
    access.dashboard_access = False
    access.signal_access = False
    access.telegram_alerts = False
    await session.flush()
    await write_admin_audit_log(
        session,
        admin_telegram_id=admin_telegram_id,
        admin_user_id=admin_user_id,
        action="user.block",
        target_user_id=user.id,
        before_value=before,
        after_value={**user_snapshot(user), "access": access_snapshot(access)},
        reason=reason,
    )
    return user


async def pause_user(
    session: AsyncSession,
    *,
    admin_telegram_id: int,
    admin_user_id: int | None,
    user: User,
) -> User:
    before = user_snapshot(user)
    user.status = "paused"
    await session.flush()
    await write_admin_audit_log(
        session,
        admin_telegram_id=admin_telegram_id,
        admin_user_id=admin_user_id,
        action="user.pause",
        target_user_id=user.id,
        before_value=before,
        after_value=user_snapshot(user),
    )
    return user


async def reset_daily_signal_usage(
    session: AsyncSession,
    *,
    admin_telegram_id: int,
    admin_user_id: int | None,
    user: User,
) -> User:
    before = user_snapshot(user)
    user.daily_signal_count = 0
    user.daily_signal_count_date = date.today()
    await session.flush()
    await write_admin_audit_log(
        session,
        admin_telegram_id=admin_telegram_id,
        admin_user_id=admin_user_id,
        action="user.daily_signal_usage.reset",
        target_user_id=user.id,
        before_value=before,
        after_value=user_snapshot(user),
    )
    return user


async def set_subscription_expiry(
    session: AsyncSession,
    *,
    admin_telegram_id: int,
    admin_user_id: int | None,
    user: User,
    expires_at: datetime | None,
) -> User:
    before = user_snapshot(user)
    user.subscription_expires_at = expires_at
    await session.flush()
    await write_admin_audit_log(
        session,
        admin_telegram_id=admin_telegram_id,
        admin_user_id=admin_user_id,
        action="user.subscription_expiry.update",
        target_user_id=user.id,
        before_value=before,
        after_value=user_snapshot(user),
    )
    return user


async def toggle_access_module(
    session: AsyncSession,
    *,
    admin_telegram_id: int,
    admin_user_id: int | None,
    user: User,
    module: str,
) -> UserAccessSettings:
    access = await get_or_create_access_settings(session, user.id)
    field = {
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
    }.get(module)
    if field is None:
        raise ValueError("Unknown access module.")
    if (
        user.telegram_id == admin_telegram_id
        and field == "admin_panel_access"
        and getattr(access, field)
    ):
        raise ValueError("Admins cannot disable their own admin access.")
    before = access_snapshot(access)
    updated = await set_access_module(session, user, module, not bool(getattr(access, field)))
    await write_admin_audit_log(
        session,
        admin_telegram_id=admin_telegram_id,
        admin_user_id=admin_user_id,
        action="user.access.toggle",
        target_user_id=user.id,
        before_value=before,
        after_value=access_snapshot(updated),
        metadata={"module": module},
    )
    return updated


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None
