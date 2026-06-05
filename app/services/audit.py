from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AdminAuditLog


async def write_admin_audit_log(
    session: AsyncSession,
    *,
    admin_telegram_id: int,
    action: str,
    admin_user_id: int | None = None,
    target_user_id: int | None = None,
    before_value: dict[str, Any] | None = None,
    after_value: dict[str, Any] | None = None,
    reason: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> AdminAuditLog:
    log = AdminAuditLog(
        admin_telegram_id=admin_telegram_id,
        admin_user_id=admin_user_id,
        action=action,
        target_user_id=target_user_id,
        before_value=before_value,
        after_value=after_value,
        reason=reason,
        metadata_=metadata,
    )
    session.add(log)
    await session.flush()
    return log
