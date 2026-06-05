from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any


@dataclass
class AdminSession:
    admin_telegram_id: int
    current_flow: str
    target_user_id: int | None = None
    step: str | None = None
    temp_data: dict[str, Any] = field(default_factory=dict)
    expires_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class AdminSessionStore:
    def __init__(self, ttl_minutes: int = 15) -> None:
        self._ttl = timedelta(minutes=ttl_minutes)
        self._sessions: dict[int, AdminSession] = {}

    def start(
        self,
        admin_telegram_id: int,
        current_flow: str,
        *,
        target_user_id: int | None = None,
        step: str | None = None,
        temp_data: dict[str, Any] | None = None,
    ) -> AdminSession:
        session = AdminSession(
            admin_telegram_id=admin_telegram_id,
            current_flow=current_flow,
            target_user_id=target_user_id,
            step=step,
            temp_data=temp_data or {},
            expires_at=datetime.now(UTC) + self._ttl,
        )
        self._sessions[admin_telegram_id] = session
        return session

    def get(self, admin_telegram_id: int) -> AdminSession | None:
        session = self._sessions.get(admin_telegram_id)
        if not session:
            return None
        if session.expires_at <= datetime.now(UTC):
            self.clear(admin_telegram_id)
            return None
        return session

    def touch(self, session: AdminSession) -> None:
        session.expires_at = datetime.now(UTC) + self._ttl

    def clear(self, admin_telegram_id: int) -> None:
        self._sessions.pop(admin_telegram_id, None)
