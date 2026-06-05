from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any


@dataclass
class UserSession:
    telegram_id: int
    current_flow: str
    step: str | None = None
    target_account_id: int | None = None
    target_trade_id: int | None = None
    temp_data: dict[str, Any] = field(default_factory=dict)
    expires_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class UserSessionStore:
    def __init__(self, ttl_minutes: int = 20) -> None:
        self._ttl = timedelta(minutes=ttl_minutes)
        self._sessions: dict[int, UserSession] = {}

    def start(
        self,
        telegram_id: int,
        current_flow: str,
        *,
        step: str | None = None,
        target_account_id: int | None = None,
        target_trade_id: int | None = None,
        temp_data: dict[str, Any] | None = None,
    ) -> UserSession:
        session = UserSession(
            telegram_id=telegram_id,
            current_flow=current_flow,
            step=step,
            target_account_id=target_account_id,
            target_trade_id=target_trade_id,
            temp_data=temp_data or {},
            expires_at=datetime.now(UTC) + self._ttl,
        )
        self._sessions[telegram_id] = session
        return session

    def get(self, telegram_id: int) -> UserSession | None:
        session = self._sessions.get(telegram_id)
        if not session:
            return None
        if session.expires_at <= datetime.now(UTC):
            self.clear(telegram_id)
            return None
        return session

    def touch(self, session: UserSession) -> None:
        session.expires_at = datetime.now(UTC) + self._ttl

    def clear(self, telegram_id: int) -> None:
        self._sessions.pop(telegram_id, None)

