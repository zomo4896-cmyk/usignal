from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.models import AdminAuditLog, Base, User
from app.services.access import get_or_create_access_settings
from app.services.users import (
    approve_user,
    create_pending_user,
    reject_user,
    suspend_user,
    toggle_access_module,
)
from app.telegram.admin.callbacks import parse_admin_callback
from app.telegram.admin.handlers import AdminBotController


class FakeTelegramClient:
    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []
        self.answered_callbacks: list[str] = []

    async def send_message(
        self,
        text: str,
        *,
        chat_id: str | None = None,
        reply_markup: dict[str, object] | None = None,
    ) -> int:
        self.messages.append({"text": text, "chat_id": chat_id, "reply_markup": reply_markup})
        return len(self.messages)

    async def answer_callback_query(self, callback_query_id: str, text: str | None = None) -> None:
        self.answered_callbacks.append(callback_query_id)


@pytest.fixture
async def session_factory() -> async_sessionmaker[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


async def _audit_count(session: AsyncSession) -> int:
    return int(await session.scalar(select(func.count()).select_from(AdminAuditLog)) or 0)


def _message(text: str, user_id: int = 123, chat_id: int = 123) -> dict[str, Any]:
    return {"from": {"id": user_id}, "chat": {"id": chat_id}, "text": text}


async def test_non_admin_cannot_access_admin_commands(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = FakeTelegramClient()
    controller = AdminBotController(
        client=client,  # type: ignore[arg-type]
        session_factory=session_factory,
        env_admin_ids=set(),
        status_provider=lambda: _status_text(),
    )

    await controller.handle_message(_message("/admin", user_id=999))

    assert client.messages[-1]["text"] == "Unauthorized."


async def test_env_admin_can_open_menu(session_factory: async_sessionmaker[AsyncSession]) -> None:
    client = FakeTelegramClient()
    controller = AdminBotController(
        client=client,  # type: ignore[arg-type]
        session_factory=session_factory,
        env_admin_ids={123},
        status_provider=lambda: _status_text(),
    )

    await controller.handle_message(_message("/admin"))

    assert "Bonus Hunter Admin Panel" in client.messages[-1]["text"]
    assert client.messages[-1]["reply_markup"]["inline_keyboard"]


async def test_admin_can_add_pending_user(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = FakeTelegramClient()
    controller = AdminBotController(
        client=client,  # type: ignore[arg-type]
        session_factory=session_factory,
        env_admin_ids={123},
        status_provider=lambda: _status_text(),
    )

    await controller.handle_message(_message("/add_user"))
    await controller.handle_message(_message("@alice"))

    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.telegram_username == "alice"))
        assert user is not None
        assert user.status == "pending"
        assert await _audit_count(session) == 1


async def test_admin_can_approve_user(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session:
        user = await create_pending_user(
            session,
            admin_telegram_id=123,
            admin_user_id=None,
            telegram_id=555,
            telegram_username="bob",
        )
        await approve_user(
            session,
            admin_telegram_id=123,
            admin_user_id=None,
            user=user,
        )
        access = await get_or_create_access_settings(session, user.id)

        assert user.status == "approved"
        assert access.dashboard_access is True
        assert access.telegram_alerts is True
        assert access.autotrade_access is False
        assert await _audit_count(session) == 2


async def test_admin_can_reject_user(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session:
        user = await create_pending_user(
            session,
            admin_telegram_id=123,
            admin_user_id=None,
            telegram_username="rejectme",
        )
        await reject_user(
            session,
            admin_telegram_id=123,
            admin_user_id=None,
            user=user,
            reason="Invalid UID",
        )

        assert user.status == "rejected"
        assert await _audit_count(session) == 2


async def test_admin_can_suspend_user(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session:
        user = await create_pending_user(
            session,
            admin_telegram_id=123,
            admin_user_id=None,
            telegram_id=777,
        )
        await approve_user(session, admin_telegram_id=123, admin_user_id=None, user=user)
        access = await get_or_create_access_settings(session, user.id)
        access.one_click_trade = True
        await suspend_user(
            session,
            admin_telegram_id=123,
            admin_user_id=None,
            user=user,
            reason="Risk Issue",
        )

        assert user.status == "suspended"
        assert access.dashboard_access is False
        assert access.autotrade_access is False
        assert access.one_click_trade is False


async def test_admin_can_toggle_access_module(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        user = await create_pending_user(
            session,
            admin_telegram_id=123,
            admin_user_id=None,
            telegram_username="modules",
        )
        access = await toggle_access_module(
            session,
            admin_telegram_id=123,
            admin_user_id=None,
            user=user,
            module="dashboard",
        )

        assert access.dashboard_access is True


async def test_autotrade_requires_safety_checks(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        user = await create_pending_user(
            session,
            admin_telegram_id=123,
            admin_user_id=None,
            telegram_username="unsafe",
        )

        with pytest.raises(ValueError, match="AutoTrade requires"):
            await toggle_access_module(
                session,
                admin_telegram_id=123,
                admin_user_id=None,
                user=user,
                module="autotrade",
            )


async def test_admin_audit_log_created_for_mutations(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        user = await create_pending_user(
            session,
            admin_telegram_id=123,
            admin_user_id=None,
            telegram_username="audit",
        )
        await approve_user(session, admin_telegram_id=123, admin_user_id=None, user=user)

        logs = (await session.scalars(select(AdminAuditLog).order_by(AdminAuditLog.id))).all()
        assert [log.action for log in logs] == ["user.create", "user.approve"]


def test_callback_data_validation() -> None:
    assert parse_admin_callback("adm:u:v:1") is not None
    assert parse_admin_callback("user:u:v:1") is None
    assert parse_admin_callback("adm::v:1") is None
    assert parse_admin_callback("adm:" + "x" * 100) is None


async def _status_text() -> str:
    return "<b>Status:</b> ok"
