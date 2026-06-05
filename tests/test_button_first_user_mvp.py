from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.models import (
    BalanceHistory,
    Base,
    BotEvent,
    SignalDeliveryLog,
    Trade,
    TradingAccount,
    User,
)
from app.services.access import get_or_create_access_settings
from app.services.account_service import (
    calculate_margin_used,
    create_account,
    update_balance,
    validate_account_settings,
)
from app.services.settings import get_admin_setting, update_admin_setting
from app.services.trade_service import check_tp_sl_hit, create_trade_from_signal
from app.services.user_signal_service import (
    ExistingSignalProvider,
    MockSignalProvider,
    get_signal_for_account,
)
from app.services.users import approve_user, create_pending_user
from app.telegram.admin.handlers import AdminBotController
from app.telegram.commands import TelegramCommandListener
from app.telegram.user_handlers import UserBotController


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


async def _approved_user(session: AsyncSession, telegram_id: int = 777) -> User:
    user = await create_pending_user(
        session,
        admin_telegram_id=123,
        admin_user_id=None,
        telegram_id=telegram_id,
        telegram_username=f"user{telegram_id}",
    )
    await approve_user(session, admin_telegram_id=123, admin_user_id=None, user=user)
    return user


async def _account(session: AsyncSession, user: User) -> TradingAccount:
    return await create_account(
        session,
        user=user,
        account_name="Lbank1",
        current_balance=Decimal("800"),
        leverage=50,
        max_trade_amount_after_leverage=Decimal("600"),
    )


def _message(text: str, user_id: int = 777, chat_id: int = 777) -> dict[str, Any]:
    return {
        "from": {"id": user_id, "username": "tester", "first_name": "Test"},
        "chat": {"id": chat_id},
        "text": text,
    }


def _callback(data: str, user_id: int = 777, chat_id: int = 777) -> dict[str, Any]:
    return {
        "id": f"cb-{data}",
        "from": {"id": user_id},
        "message": {"chat": {"id": chat_id}},
        "data": data,
    }


async def test_start_creates_pending_user_and_notifies_admin(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = FakeTelegramClient()
    controller = UserBotController(
        client=client,  # type: ignore[arg-type]
        session_factory=session_factory,
        admin_ids_provider=lambda: {123},
    )

    await controller.handle_message(_message("/start", user_id=888))

    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.telegram_id == 888))
        assert user is not None
    assert user.status == "pending"
    assert "New access request" in client.messages[0]["text"]
    assert "pending admin approval" in client.messages[-1]["text"]
    assert client.messages[-1]["reply_markup"] == {
        "inline_keyboard": [
            [{"text": "🔄 Check Status", "callback_data": "user:main"}],
            [{"text": "❓ Help", "callback_data": "user:help"}],
        ]
    }


async def test_approved_user_can_create_account_with_wizard(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        await _approved_user(session)
        await session.commit()
    client = FakeTelegramClient()
    controller = UserBotController(
        client=client,  # type: ignore[arg-type]
        session_factory=session_factory,
        admin_ids_provider=lambda: set(),
    )

    await controller.handle_callback(_callback("user:add_account"))
    await controller.handle_message(_message("Lbank1"))
    await controller.handle_message(_message("800"))
    await controller.handle_callback(_callback("user:lev:50"))
    await controller.handle_message(_message("600"))
    await controller.handle_callback(_callback("user:account:save"))

    async with session_factory() as session:
        account = await session.scalar(
            select(TradingAccount).where(TradingAccount.account_name == "Lbank1")
        )
        assert account is not None
        assert account.current_balance == Decimal("800")
        assert account.leverage == 50
    assert "saved successfully" in client.messages[-1]["text"]


async def test_account_validation_and_margin_calculation(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        user = await _approved_user(session)
        assert calculate_margin_used(Decimal("600"), 50) == Decimal("12")
        with pytest.raises(ValueError, match="cannot exceed"):
            await validate_account_settings(
                session,
                user_id=user.id,
                account_name="Lbank1",
                current_balance=Decimal("10"),
                leverage=10,
                max_trade_amount_after_leverage=Decimal("200"),
            )


async def test_signal_request_increments_usage_and_blocks_when_balance_update_required(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        user = await _approved_user(session)
        account = await _account(session, user)
        signal = await get_signal_for_account(
            session, user=user, account=account, provider=MockSignalProvider()
        )
        assert signal is not None
        assert user.daily_signal_count == 1
        account.balance_update_required = True
        with pytest.raises(ValueError, match="update your current account balance"):
            await get_signal_for_account(
                session, user=user, account=account, provider=MockSignalProvider()
            )


async def test_signal_request_respects_access_module_and_cooldown(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        user = await _approved_user(session)
        account = await _account(session, user)
        access = await get_or_create_access_settings(session, user.id)
        access.signal_access = False
        with pytest.raises(ValueError, match="Signal access is disabled"):
            await get_signal_for_account(
                session, user=user, account=account, provider=MockSignalProvider()
            )
        access.signal_access = True
        await update_admin_setting(
            session,
            admin_telegram_id=123,
            admin_user_id=None,
            key="signal_limits",
            value={
                "daily_signal_limit": 5,
                "one_active_trade_per_account": True,
                "signal_cooldown_minutes": 60,
            },
        )
        assert await get_signal_for_account(
            session, user=user, account=account, provider=MockSignalProvider()
        )
        with pytest.raises(ValueError, match="cooldown"):
            await get_signal_for_account(
                session, user=user, account=account, provider=MockSignalProvider()
            )


async def test_trade_tp_sl_hit_logic_for_long_and_short(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        user = await _approved_user(session)
        account = await _account(session, user)
        signal = await MockSignalProvider().get_signal_for_account(session, account)
        assert signal is not None
        long_trade = await create_trade_from_signal(
            session, user=user, account=account, signal=signal
        )
        assert check_tp_sl_hit(long_trade, Decimal("65801")) == "tp1_hit"
        assert check_tp_sl_hit(long_trade, Decimal("64299")) == "sl_hit"
        signal.direction = "SHORT"
        signal.take_profit_1 = Decimal("64000")
        signal.take_profit_2 = Decimal("63500")
        signal.take_profit_3 = Decimal("63000")
        signal.stop_loss = Decimal("66000")
        short_trade = await create_trade_from_signal(
            session, user=user, account=account, signal=signal
        )
        assert check_tp_sl_hit(short_trade, Decimal("63999")) == "tp1_hit"
        assert check_tp_sl_hit(short_trade, Decimal("66001")) == "sl_hit"


async def test_balance_update_clears_balance_required_gate(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        user = await _approved_user(session)
        account = await _account(session, user)
        account.balance_update_required = True

        history = await update_balance(session, account=account, new_balance=Decimal("845"))

        assert account.current_balance == Decimal("845")
        assert account.balance_update_required is False
        assert history.old_balance == Decimal("800")
        assert history.new_balance == Decimal("845")


async def test_follow_signal_creates_active_trade(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        user = await _approved_user(session)
        account = await _account(session, user)
        await session.commit()
        account_id = account.id
    client = FakeTelegramClient()
    controller = UserBotController(
        client=client,  # type: ignore[arg-type]
        session_factory=session_factory,
        admin_ids_provider=lambda: set(),
        signal_provider=MockSignalProvider(),
    )

    await controller.handle_callback(_callback(f"user:signal:account:{account_id}"))
    async with session_factory() as session:
        delivery = await session.scalar(
            select(SignalDeliveryLog).where(SignalDeliveryLog.status == "offered")
        )
        assert delivery is not None
        signal_id = delivery.signal_id
    await controller.handle_callback(_callback(f"user:signal:follow:{signal_id}:{account_id}"))

    async with session_factory() as session:
        trades = list((await session.scalars(select(Trade))).all())
        assert len(trades) == 1
        assert trades[0].status == "active"
    assert "Active trade created" in client.messages[-1]["text"]


async def test_configurable_support_and_disclaimer_copy_is_used(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        user = await _approved_user(session)
        account = await _account(session, user)
        await update_admin_setting(
            session,
            admin_telegram_id=123,
            admin_user_id=None,
            key="support",
            value={"contact_text": "Support: @usignalhelp"},
        )
        await update_admin_setting(
            session,
            admin_telegram_id=123,
            admin_user_id=None,
            key="disclaimer",
            value={"text": "Signal-only test disclaimer."},
        )
        await session.commit()
        account_id = account.id
    client = FakeTelegramClient()
    controller = UserBotController(
        client=client,  # type: ignore[arg-type]
        session_factory=session_factory,
        admin_ids_provider=lambda: set(),
        signal_provider=MockSignalProvider(),
    )

    await controller.handle_message(_message("/start"))
    await controller.handle_callback(_callback(f"user:signal:account:{account_id}"))

    assert any("Support: @usignalhelp" in message["text"] for message in client.messages)
    assert "Signal-only test disclaimer." in client.messages[-1]["text"]


async def test_account_edit_flow_updates_existing_account(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        user = await _approved_user(session)
        account = await _account(session, user)
        await session.commit()
        account_id = account.id
    client = FakeTelegramClient()
    controller = UserBotController(
        client=client,  # type: ignore[arg-type]
        session_factory=session_factory,
        admin_ids_provider=lambda: set(),
    )

    await controller.handle_callback(_callback(f"user:account:editfield:{account_id}:max"))
    await controller.handle_message(_message("700"))

    async with session_factory() as session:
        account = await session.get(TradingAccount, account_id)
        assert account is not None
        assert account.max_trade_amount_after_leverage == Decimal("700")
    assert any("Account updated" in message["text"] for message in client.messages)


async def test_skip_signal_logs_delivery_status(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        user = await _approved_user(session)
        account = await _account(session, user)
        await session.commit()
        account_id = account.id
    client = FakeTelegramClient()
    controller = UserBotController(
        client=client,  # type: ignore[arg-type]
        session_factory=session_factory,
        admin_ids_provider=lambda: set(),
        signal_provider=MockSignalProvider(),
    )

    await controller.handle_callback(_callback(f"user:signal:account:{account_id}"))
    async with session_factory() as session:
        offered = await session.scalar(
            select(SignalDeliveryLog).where(SignalDeliveryLog.status == "offered")
        )
        assert offered is not None
        signal_id = offered.signal_id
    await controller.handle_callback(_callback(f"user:signal:skip:{signal_id}:{account_id}"))

    async with session_factory() as session:
        skipped = await session.scalar(
            select(SignalDeliveryLog).where(SignalDeliveryLog.status == "skipped")
        )
        assert skipped is not None


async def test_replayed_follow_callback_is_blocked(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        user = await _approved_user(session)
        account = await _account(session, user)
        await session.commit()
        account_id = account.id
    client = FakeTelegramClient()
    controller = UserBotController(
        client=client,  # type: ignore[arg-type]
        session_factory=session_factory,
        admin_ids_provider=lambda: set(),
        signal_provider=MockSignalProvider(),
    )

    await controller.handle_callback(_callback(f"user:signal:account:{account_id}"))
    async with session_factory() as session:
        offered = await session.scalar(
            select(SignalDeliveryLog).where(SignalDeliveryLog.status == "offered")
        )
        assert offered is not None
        signal_id = offered.signal_id
    await controller.handle_callback(_callback(f"user:signal:follow:{signal_id}:{account_id}"))
    await controller.handle_callback(_callback(f"user:signal:follow:{signal_id}:{account_id}"))

    async with session_factory() as session:
        trades = list((await session.scalars(select(Trade))).all())
        assert len(trades) == 1
    assert "no longer active" in client.messages[-1]["text"]


async def test_balance_update_after_trade_uses_tp_sl_reason(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        user = await _approved_user(session)
        account = await _account(session, user)
        signal = await MockSignalProvider().get_signal_for_account(session, account)
        trade = await create_trade_from_signal(session, user=user, account=account, signal=signal)
        trade.status = "sl_hit"
        account.balance_update_required = True
        await session.commit()
        account_id = account.id
        trade_id = trade.id
    client = FakeTelegramClient()
    controller = UserBotController(
        client=client,  # type: ignore[arg-type]
        session_factory=session_factory,
        admin_ids_provider=lambda: set(),
    )

    await controller.handle_callback(_callback(f"user:balance:update:{account_id}:{trade_id}"))
    await controller.handle_message(_message("760"))

    async with session_factory() as session:
        history = await session.scalar(select(BalanceHistory))
        assert history is not None
        assert history.reason == "after_sl"


async def test_admin_setting_edit_broadcast_logs_and_manual_signal(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        await _approved_user(session, telegram_id=900)
        account_user = await _approved_user(session, telegram_id=901)
        account = await _account(session, account_user)
        await session.commit()
        account_id = account.id
    client = FakeTelegramClient()
    admin = AdminBotController(
        client=client,  # type: ignore[arg-type]
        session_factory=session_factory,
        env_admin_ids={123},
        status_provider=lambda: _status_text(),
    )

    await admin.handle_callback(_admin_callback("adm:settoggle:sd:en"))
    async with session_factory() as session:
        assert (await get_admin_setting(session, "signal_delivery"))["enabled"] is False
    await admin.handle_callback(_admin_callback("adm:broadcast"))
    await admin.handle_message(_admin_message("Hello members"))
    await admin.handle_callback(_admin_callback("adm:bcast:send"))
    async with session_factory() as session:
        event = await session.scalar(
            select(BotEvent).where(BotEvent.event_type == "broadcast.sent")
        )
        assert event is not None
    await admin.handle_callback(_admin_callback("adm:logs:events"))
    assert "Recent Bot Events" in client.messages[-1]["text"]

    await admin.handle_callback(_admin_callback("adm:manual"))
    values = ["BTCUSDT", "LONG", "65000", "64300", "65800", "66400", "67200", "20", "0.5", "60"]
    for value in values:
        await admin.handle_message(_admin_message(value))
    async with session_factory() as session:
        manual = await ExistingSignalProvider().get_signal_for_account(
            session, await session.get(TradingAccount, account_id)
        )
        assert manual is not None
        assert manual.strategy == "manual-admin-signal"


async def test_admin_can_edit_support_and_disclaimer_text(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = FakeTelegramClient()
    admin = AdminBotController(
        client=client,  # type: ignore[arg-type]
        session_factory=session_factory,
        env_admin_ids={123},
        status_provider=lambda: _status_text(),
    )

    await admin.handle_callback(_admin_callback("adm:setfield:sp:text"))
    await admin.handle_message(_admin_message("Support desk: @usignalhelp"))
    await admin.handle_callback(_admin_callback("adm:setfield:dc:text"))
    await admin.handle_message(_admin_message("Signals only. No orders are placed."))

    async with session_factory() as session:
        assert (await get_admin_setting(session, "support"))["contact_text"] == (
            "Support desk: @usignalhelp"
        )
        assert (await get_admin_setting(session, "disclaimer"))["text"] == (
            "Signals only. No orders are placed."
        )


async def test_command_listener_does_not_advertise_legacy_user_commands(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = FakeTelegramClient()
    listener = TelegramCommandListener(
        "test-token",
        admin_user_ids=set(),
        client=client,  # type: ignore[arg-type]
        status_provider=lambda: _status_text(),
        session_factory=session_factory,
    )

    await listener._handle("/help", chat_id="777")  # noqa: SLF001

    assert "/status" not in client.messages[-1]["text"]
    assert "/start" in client.messages[-1]["text"]


async def test_command_listener_routes_admin_start_to_admin_panel(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = FakeTelegramClient()
    listener = TelegramCommandListener(
        "test-token",
        admin_user_ids={123},
        client=client,  # type: ignore[arg-type]
        status_provider=lambda: _status_text(),
        session_factory=session_factory,
    )

    await listener._route_message(_message("/start", user_id=123))  # noqa: SLF001

    assert "Bonus Hunter Admin Panel" in client.messages[-1]["text"]
    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.telegram_id == 123))
        assert user is None


async def _status_text() -> str:
    return "<b>Status:</b> ok"


def _admin_message(text: str, user_id: int = 123, chat_id: int = 123) -> dict[str, Any]:
    return {"from": {"id": user_id}, "chat": {"id": chat_id}, "text": text}


def _admin_callback(data: str, user_id: int = 123, chat_id: int = 123) -> dict[str, Any]:
    return {
        "id": f"cb-{data}",
        "from": {"id": user_id},
        "message": {"chat": {"id": chat_id}},
        "data": data,
    }
