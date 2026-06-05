from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User, UserAccessSettings


@dataclass(frozen=True)
class AdminIdentity:
    telegram_id: int
    user_id: int | None
    source: str


async def get_admin_identity(
    session: AsyncSession,
    *,
    telegram_id: int,
    env_admin_ids: set[int],
) -> AdminIdentity | None:
    if telegram_id in env_admin_ids:
        user = await session.scalar(select(User).where(User.telegram_id == telegram_id))
        return AdminIdentity(
            telegram_id=telegram_id, user_id=user.id if user else None, source="env"
        )

    stmt = (
        select(User)
        .join(UserAccessSettings, UserAccessSettings.user_id == User.id)
        .where(
            User.telegram_id == telegram_id,
            User.role == "admin",
            User.status == "approved",
            UserAccessSettings.admin_panel_access.is_(True),
        )
    )
    user = await session.scalar(stmt)
    if not user:
        return None
    return AdminIdentity(telegram_id=telegram_id, user_id=user.id, source="db")
