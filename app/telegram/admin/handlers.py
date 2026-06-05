from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import (
    AdminAuditLog,
    BalanceHistory,
    BotEvent,
    SignalDeliveryLog,
    Trade,
    TradingAccount,
    User,
)
from app.services.access import get_or_create_access_settings, reset_access_defaults
from app.services.audit import write_admin_audit_log
from app.services.risk import get_or_create_risk_settings, risk_snapshot, set_risk_setting
from app.services.settings import DEFAULT_SYSTEM_SETTINGS, get_admin_setting, update_admin_setting
from app.services.user_signal_service import create_manual_signal
from app.services.users import (
    approve_user,
    assign_partner,
    block_user,
    create_pending_user_from_identifier,
    get_user,
    list_pending_users,
    list_users,
    pause_user,
    reject_user,
    reset_daily_signal_usage,
    search_users,
    set_subscription_expiry,
    set_user_role,
    suspend_user,
    toggle_access_module,
    unsuspend_user,
    user_snapshot,
)
from app.telegram.admin.callbacks import AdminCallback, int_part, parse_admin_callback
from app.telegram.admin.menus import (
    access_keyboard,
    admin_home_keyboard,
    completion_settings_keyboard,
    configure_keyboard,
    confirm_keyboard,
    keyboard,
    logs_keyboard,
    partner_keyboard,
    pending_users_keyboard,
    reason_keyboard,
    risk_keyboard,
    role_keyboard,
    settings_keyboard,
    user_actions_keyboard,
    users_list_keyboard,
)
from app.telegram.admin.permissions import AdminIdentity, get_admin_identity
from app.telegram.admin.sessions import AdminSessionStore
from app.telegram.client import TelegramClient
from app.utils.html import html_escape
from app.utils.rate_limit import AsyncRateLimiter

StatusProvider = Callable[[], Awaitable[str]]

REASONS = {
    "invalid_uid": "Invalid UID",
    "missing_api": "Missing API",
    "duplicate_account": "Duplicate Account",
    "not_under_partner": "Not Under Partner",
    "risk_issue": "Risk Issue",
    "invalid_api": "Invalid API",
    "payment_issue": "Payment Issue",
    "abuse": "Abuse",
    "manual_review": "Manual Review",
    "other": "Other",
    "none": "",
}

SETTING_FIELDS = {
    ("sd", "en"): ("signal_delivery", "enabled", "bool"),
    ("sl", "daily"): ("signal_limits", "daily_signal_limit", "int"),
    ("sl", "one"): ("signal_limits", "one_active_trade_per_account", "bool"),
    ("sl", "cool"): ("signal_limits", "signal_cooldown_minutes", "int"),
    ("rl", "minlev"): ("risk_limits", "min_leverage", "int"),
    ("rl", "maxlev"): ("risk_limits", "max_leverage", "int"),
    ("rl", "maxexp"): ("risk_limits", "max_trade_amount_after_leverage", "decimal_or_none"),
    ("rl", "margin"): ("risk_limits", "max_margin_percent", "decimal"),
    ("rl", "minbal"): ("risk_limits", "min_account_balance", "decimal"),
    ("rl", "maxuser"): ("risk_limits", "max_active_trades_per_user", "int"),
    ("rl", "maxacct"): ("risk_limits", "max_active_trades_per_account", "int"),
    ("pm", "sigmock"): ("provider_modes", "mock_signal_mode", "bool"),
    ("pm", "mktmock"): ("provider_modes", "mock_market_data_mode", "bool"),
    ("mm", "en"): ("maintenance_mode", "enabled", "bool"),
    ("sp", "text"): ("support", "contact_text", "str"),
    ("dc", "text"): ("disclaimer", "text", "str"),
}


class AdminBotController:
    def __init__(
        self,
        *,
        client: TelegramClient,
        session_factory: async_sessionmaker[AsyncSession],
        env_admin_ids: set[int],
        status_provider: StatusProvider,
        session_ttl_minutes: int = 15,
    ) -> None:
        self._client = client
        self._session_factory = session_factory
        self._env_admin_ids = env_admin_ids
        self._status_provider = status_provider
        self._sessions = AdminSessionStore(session_ttl_minutes)
        self._rate_limiters: dict[int, AsyncRateLimiter] = {}

    def has_session(self, admin_telegram_id: int) -> bool:
        return self._sessions.get(admin_telegram_id) is not None

    async def handle_message(self, message: dict[str, Any]) -> None:
        user = message.get("from") or {}
        admin_telegram_id = int(user.get("id") or 0)
        chat_id = str((message.get("chat") or {}).get("id") or admin_telegram_id)
        text = str(message.get("text") or "").strip()
        if not text:
            return
        await self._for_admin(
            admin_telegram_id,
            chat_id,
            lambda db, identity: self._handle_authorized_message(db, identity, chat_id, text),
        )

    async def handle_callback(self, callback_query: dict[str, Any]) -> None:
        user = callback_query.get("from") or {}
        admin_telegram_id = int(user.get("id") or 0)
        message = callback_query.get("message") or {}
        chat_id = str((message.get("chat") or {}).get("id") or admin_telegram_id)
        data = str(callback_query.get("data") or "")
        callback_id = str(callback_query.get("id") or "")
        if callback_id:
            await self._client.answer_callback_query(callback_id)
        parsed = parse_admin_callback(data)
        if not parsed:
            await self._client.send_message("Invalid admin action.", chat_id=chat_id)
            return
        await self._for_admin(
            admin_telegram_id,
            chat_id,
            lambda db, identity: self._handle_authorized_callback(db, identity, chat_id, parsed),
        )

    async def _for_admin(
        self,
        admin_telegram_id: int,
        chat_id: str,
        func: Callable[[AsyncSession, AdminIdentity], Awaitable[None]],
    ) -> None:
        limiter = self._rate_limiters.setdefault(admin_telegram_id, AsyncRateLimiter(0.25))
        async with self._session_factory() as db:
            identity = await get_admin_identity(
                db, telegram_id=admin_telegram_id, env_admin_ids=self._env_admin_ids
            )
            if identity is None:
                await self._client.send_message("Unauthorized.", chat_id=chat_id)
                return
            await limiter.run(lambda: func(db, identity))

    async def _handle_authorized_message(
        self,
        db: AsyncSession,
        identity: AdminIdentity,
        chat_id: str,
        text: str,
    ) -> None:
        command = text.split()[0].lower()
        if command in {"/admin", "/start"}:
            self._sessions.clear(identity.telegram_id)
            await self._show_home(chat_id)
        elif command == "/users":
            await self._show_users(db, chat_id)
        elif command == "/add_user":
            self._sessions.start(identity.telegram_id, "add_user", step="identifier")
            await self._client.send_message(
                "Please enter the user's Telegram ID, username, phone, or Bitunix UID.",
                chat_id=chat_id,
            )
        elif command == "/pending_users":
            await self._show_pending(db, chat_id)
        elif command == "/find_user":
            self._sessions.start(identity.telegram_id, "find_user", step="query")
            await self._client.send_message(
                "Search user by Telegram username, Telegram ID, Bitunix UID, "
                "referral code, or phone.",
                chat_id=chat_id,
            )
        elif command == "/settings":
            await self._client.send_message(
                "<b>Basic Settings</b>", chat_id=chat_id, reply_markup=settings_keyboard()
            )
        elif command == "/help_admin":
            await self._client.send_message(
                "Commands: /admin /users /add_user /pending_users /find_user /settings /help_admin",
                chat_id=chat_id,
            )
        else:
            await self._handle_session_input(db, identity, chat_id, text)

    async def _handle_session_input(
        self,
        db: AsyncSession,
        identity: AdminIdentity,
        chat_id: str,
        text: str,
    ) -> None:
        session = self._sessions.get(identity.telegram_id)
        if not session:
            await self._client.send_message("Use /admin to open the admin panel.", chat_id=chat_id)
            return
        self._sessions.touch(session)
        if session.current_flow == "add_user" and session.step == "identifier":
            matches = await search_users(db, text, limit=1)
            if matches:
                self._sessions.clear(identity.telegram_id)
                await self._show_user(db, chat_id, matches[0])
                return
            created = await create_pending_user_from_identifier(
                db,
                admin_telegram_id=identity.telegram_id,
                admin_user_id=identity.user_id,
                identifier=text,
            )
            await db.commit()
            await self._client.send_message(
                "Pending user created.\n\nSelect user role:",
                chat_id=chat_id,
                reply_markup=role_keyboard(created.id),
            )
            return
        if session.current_flow == "find_user" and session.step == "query":
            self._sessions.clear(identity.telegram_id)
            matches = await search_users(db, text)
            await self._show_search_results(chat_id, matches)
            return
        if session.current_flow == "partner_search" and session.target_user_id:
            matches = [
                user
                for user in await search_users(db, text)
                if user.role in {"agent", "partner", "admin"}
            ]
            rows = [
                [
                    (
                        f"{match.telegram_username or match.display_name or match.id}",
                        f"adm:part:set:{session.target_user_id}:{match.id}",
                    )
                ]
                for match in matches[:10]
            ]
            rows.append([("No Partner", f"adm:part:none:{session.target_user_id}")])
            await self._client.send_message(
                "Select partner/agent:", chat_id=chat_id, reply_markup=keyboard(rows)
            )
            return
        if session.current_flow == "note" and session.target_user_id:
            target = await get_user(db, session.target_user_id)
            if not target:
                await self._client.send_message("User not found.", chat_id=chat_id)
                return
            before = user_snapshot(target)
            target.notes = text[:1000]
            await write_admin_audit_log(
                db,
                admin_telegram_id=identity.telegram_id,
                admin_user_id=identity.user_id,
                action="user.note.update",
                target_user_id=target.id,
                before_value=before,
                after_value=user_snapshot(target),
            )
            await db.commit()
            self._sessions.clear(identity.telegram_id)
            await self._client.send_message("✅ Saved successfully.", chat_id=chat_id)
            await self._show_user(db, chat_id, target)
            return
        if session.current_flow == "risk_set" and session.target_user_id and session.step:
            target = await get_user(db, session.target_user_id)
            if not target:
                await self._client.send_message("User not found.", chat_id=chat_id)
                return
            value: Any = (
                [item.strip() for item in text.split(",")]
                if session.step == "allowed_symbols"
                else text
            )
            risk = await set_risk_setting(db, target, session.step, value)
            await write_admin_audit_log(
                db,
                admin_telegram_id=identity.telegram_id,
                admin_user_id=identity.user_id,
                action="user.risk.update",
                target_user_id=target.id,
                after_value=risk_snapshot(risk),
                metadata={"setting": session.step},
            )
            await db.commit()
            self._sessions.clear(identity.telegram_id)
            await self._client.send_message("✅ Saved successfully.", chat_id=chat_id)
            return
        if session.current_flow == "set_expiry" and session.target_user_id:
            target = await get_user(db, session.target_user_id)
            if not target:
                await self._client.send_message("User not found.", chat_id=chat_id)
                return
            expires_at = None
            if text.lower() not in {"none", "clear", "never"}:
                try:
                    expires_at = datetime.fromisoformat(text).replace(tzinfo=UTC)
                except ValueError:
                    await self._client.send_message(
                        "Enter ISO date/time like 2026-12-31T23:59:59, or 'none'.",
                        chat_id=chat_id,
                    )
                    return
            await set_subscription_expiry(
                db,
                admin_telegram_id=identity.telegram_id,
                admin_user_id=identity.user_id,
                user=target,
                expires_at=expires_at,
            )
            await db.commit()
            self._sessions.clear(identity.telegram_id)
            await self._client.send_message("✅ Saved successfully.", chat_id=chat_id)
            await self._show_user(db, chat_id, target)
            return
        if session.current_flow == "setting_set" and session.step:
            group, field = session.step.split(":", 1)
            await self._set_config_value(db, identity, group, field, text)
            await db.commit()
            self._sessions.clear(identity.telegram_id)
            await self._client.send_message("✅ Setting saved.", chat_id=chat_id)
            await self._show_completion_settings(db, chat_id)
            return
        if session.current_flow == "broadcast" and session.step == "message":
            session.temp_data["message"] = text[:3500]
            session.step = "confirm"
            await self._client.send_message(
                f"<b>Confirm Broadcast</b>\n\n{html_escape(session.temp_data['message'])}",
                chat_id=chat_id,
                reply_markup=keyboard(
                    [[("Send Broadcast", "adm:bcast:send"), ("Cancel", "adm:home")]]
                ),
            )
            return
        if session.current_flow == "manual_signal" and session.step:
            await self._handle_manual_signal_input(db, identity, chat_id, text, session)
            return
        if session.current_flow in {"settings_add_symbol", "settings_remove_symbol"}:
            current = await get_admin_setting(db, "allowed_symbols")
            symbols = set(current.get("symbols") or [])
            symbol = text.strip().upper()
            if session.current_flow == "settings_add_symbol":
                symbols.add(symbol)
            else:
                symbols.discard(symbol)
            await update_admin_setting(
                db,
                admin_telegram_id=identity.telegram_id,
                admin_user_id=identity.user_id,
                key="allowed_symbols",
                value={"symbols": sorted(symbols)},
            )
            await db.commit()
            self._sessions.clear(identity.telegram_id)
            await self._client.send_message("✅ Saved successfully.", chat_id=chat_id)
            return
        await self._client.send_message(
            "Session expired. Use /admin to start again.", chat_id=chat_id
        )

    async def _handle_authorized_callback(
        self,
        db: AsyncSession,
        identity: AdminIdentity,
        chat_id: str,
        callback: AdminCallback,
    ) -> None:
        parts = callback.parts
        try:
            if parts == ["adm", "home"]:
                self._sessions.clear(identity.telegram_id)
                await self._show_home(chat_id)
            elif parts == ["adm", "add"]:
                self._sessions.start(identity.telegram_id, "add_user", step="identifier")
                await self._client.send_message(
                    "Please enter the user's Telegram ID, username, phone, or Bitunix UID.",
                    chat_id=chat_id,
                )
            elif parts == ["adm", "find"]:
                self._sessions.start(identity.telegram_id, "find_user", step="query")
                await self._client.send_message(
                    "Search user by Telegram username, Telegram ID, Bitunix UID, "
                    "referral code, or phone.",
                    chat_id=chat_id,
                )
            elif parts == ["adm", "pending"]:
                await self._show_pending(db, chat_id)
            elif parts == ["adm", "users"]:
                await self._show_users(db, chat_id)
            elif parts == ["adm", "settings"]:
                await self._client.send_message(
                    "<b>Settings</b>",
                    chat_id=chat_id,
                    reply_markup=completion_settings_keyboard(),
                )
            elif parts == ["adm", "sigsettings"]:
                await self._show_signal_settings(db, chat_id)
            elif parts == ["adm", "risklimits"]:
                await self._show_risk_limits(db, chat_id)
            elif parts == ["adm", "botsettings"]:
                await self._show_bot_settings(db, chat_id)
            elif parts == ["adm", "broadcast"]:
                self._sessions.start(identity.telegram_id, "broadcast", step="message")
                await self._client.send_message("Enter broadcast message:", chat_id=chat_id)
            elif parts == ["adm", "logs"]:
                await self._client.send_message(
                    "<b>Logs</b>", chat_id=chat_id, reply_markup=logs_keyboard()
                )
            elif len(parts) == 3 and parts[1] == "logs":
                await self._show_logs(db, chat_id, parts[2])
            elif parts == ["adm", "manual"]:
                self._sessions.start(identity.telegram_id, "manual_signal", step="symbol")
                await self._client.send_message(
                    "Enter symbol, for example BTCUSDT:", chat_id=chat_id
                )
            elif len(parts) == 4 and parts[1] == "setfield":
                await self._begin_setting_edit(identity, chat_id, parts[2], parts[3])
            elif len(parts) == 4 and parts[1] == "settoggle":
                await self._toggle_config_value(db, identity, chat_id, parts[2], parts[3])
            elif parts == ["adm", "bcast", "send"]:
                await self._send_broadcast(db, identity, chat_id)
            elif parts == ["adm", "status"]:
                await self._client.send_message(await self._status_provider(), chat_id=chat_id)
            elif len(parts) >= 4 and parts[1] == "u":
                await self._handle_user_callback(db, identity, chat_id, callback)
            elif len(parts) >= 4 and parts[1] == "role":
                await self._handle_role_callback(db, identity, chat_id, callback)
            elif len(parts) >= 3 and parts[1] == "rolemenu":
                user_id = int_part(callback, 2)
                if user_id:
                    await self._client.send_message(
                        "Select user role:", chat_id=chat_id, reply_markup=role_keyboard(user_id)
                    )
            elif len(parts) >= 3 and parts[1] == "partner":
                user_id = int_part(callback, 2)
                if user_id:
                    await self._client.send_message(
                        "Assign this user under which partner/agent?",
                        chat_id=chat_id,
                        reply_markup=partner_keyboard(user_id),
                    )
            elif len(parts) >= 4 and parts[1] == "part":
                await self._handle_partner_callback(db, identity, chat_id, callback)
            elif len(parts) >= 3 and parts[1] == "access":
                await self._show_access(db, chat_id, int(parts[2]))
            elif len(parts) >= 5 and parts[1] == "acc":
                await self._handle_access_callback(db, identity, chat_id, callback)
            elif len(parts) >= 3 and parts[1] == "risk":
                await self._handle_risk_callback(db, identity, chat_id, callback)
            elif len(parts) >= 4 and parts[1] == "reason":
                await self._client.send_message(
                    "Are you sure?",
                    chat_id=chat_id,
                    reply_markup=confirm_keyboard(
                        parts[2], int(parts[3]), parts[4] if len(parts) > 4 else "other"
                    ),
                )
            elif len(parts) >= 5 and parts[1] == "confirm":
                await self._handle_confirm_callback(db, identity, chat_id, callback)
            elif len(parts) >= 3 and parts[1] == "set":
                await self._handle_settings_callback(db, identity, chat_id, callback)
            elif parts[1] in {"set_add_symbol", "set_remove_symbol", "set_reset_symbols"}:
                await self._handle_settings_callback(db, identity, chat_id, callback)
            else:
                await self._client.send_message("Invalid admin action.", chat_id=chat_id)
        except ValueError as exc:
            await db.rollback()
            await self._client.send_message(f"Error: {html_escape(exc)}", chat_id=chat_id)

    async def _handle_user_callback(
        self,
        db: AsyncSession,
        identity: AdminIdentity,
        chat_id: str,
        callback: AdminCallback,
    ) -> None:
        action = callback.parts[2]
        user_id = int_part(callback, 3)
        if user_id is None:
            raise ValueError("Invalid user ID.")
        user = await get_user(db, user_id)
        if not user:
            raise ValueError("User not found.")
        if action == "v":
            await self._show_user(db, chat_id, user)
        elif action == "accounts":
            await self._show_user_accounts(db, chat_id, user)
        elif action == "trades":
            await self._show_user_trades(db, chat_id, user)
        elif action == "balances":
            await self._show_user_balance_history(db, chat_id, user)
        elif action == "resetusage":
            await reset_daily_signal_usage(
                db,
                admin_telegram_id=identity.telegram_id,
                admin_user_id=identity.user_id,
                user=user,
            )
            await db.commit()
            await self._client.send_message("✅ Daily signal usage reset.", chat_id=chat_id)
            await self._show_user(db, chat_id, user)
        elif action == "expiry":
            self._sessions.start(identity.telegram_id, "set_expiry", target_user_id=user.id)
            await self._client.send_message(
                "Enter subscription expiry as ISO date/time, or 'none' to clear.",
                chat_id=chat_id,
            )
        elif action == "block":
            await block_user(
                db,
                admin_telegram_id=identity.telegram_id,
                admin_user_id=identity.user_id,
                user=user,
            )
            await db.commit()
            await self._client.send_message("✅ User blocked.", chat_id=chat_id)
            await self._show_user(db, chat_id, user)
        elif action == "pause":
            await pause_user(
                db,
                admin_telegram_id=identity.telegram_id,
                admin_user_id=identity.user_id,
                user=user,
            )
            await db.commit()
            await self._client.send_message("✅ User paused.", chat_id=chat_id)
            await self._show_user(db, chat_id, user)
        elif action == "cfg":
            await self._client.send_message(
                "Configure user:", chat_id=chat_id, reply_markup=configure_keyboard(user.id)
            )
        elif action == "ap":
            await approve_user(
                db,
                admin_telegram_id=identity.telegram_id,
                admin_user_id=identity.user_id,
                user=user,
            )
            await db.commit()
            await self._notify_approved(db, user)
            await self._client.send_message("✅ Saved successfully.", chat_id=chat_id)
            await self._show_user(db, chat_id, user)
        elif action == "rj":
            await self._client.send_message(
                "Please select rejection reason:",
                chat_id=chat_id,
                reply_markup=reason_keyboard("reject", user.id),
            )
        elif action == "su":
            await self._client.send_message(
                "Why suspend this user?",
                chat_id=chat_id,
                reply_markup=reason_keyboard("suspend", user.id),
            )
        elif action == "un":
            await self._client.send_message(
                "Are you sure?",
                chat_id=chat_id,
                reply_markup=confirm_keyboard("unsuspend", user.id),
            )
        else:
            raise ValueError("Invalid user action.")

    async def _handle_role_callback(
        self,
        db: AsyncSession,
        identity: AdminIdentity,
        chat_id: str,
        callback: AdminCallback,
    ) -> None:
        user_id = int_part(callback, 2)
        role = callback.parts[3] if len(callback.parts) > 3 else ""
        user = await get_user(db, user_id or 0)
        if not user:
            raise ValueError("User not found.")
        if role == "admin":
            await self._client.send_message(
                "Are you sure?",
                chat_id=chat_id,
                reply_markup=confirm_keyboard("role_admin", user.id),
            )
            return
        await set_user_role(
            db,
            admin_telegram_id=identity.telegram_id,
            admin_user_id=identity.user_id,
            user=user,
            role=role,
        )
        await db.commit()
        await self._client.send_message(
            "Assign this user under which partner/agent?",
            chat_id=chat_id,
            reply_markup=partner_keyboard(user.id),
        )

    async def _handle_partner_callback(
        self,
        db: AsyncSession,
        identity: AdminIdentity,
        chat_id: str,
        callback: AdminCallback,
    ) -> None:
        mode = callback.parts[2]
        user_id = int_part(callback, 3)
        if user_id is None:
            raise ValueError("Invalid user ID.")
        user = await get_user(db, user_id)
        if not user:
            raise ValueError("User not found.")
        if mode == "none":
            await assign_partner(
                db,
                admin_telegram_id=identity.telegram_id,
                admin_user_id=identity.user_id,
                user=user,
                partner_id=None,
            )
            await db.commit()
            await self._show_access(db, chat_id, user.id)
        elif mode in {"search", "ref"}:
            self._sessions.start(
                identity.telegram_id, "partner_search", target_user_id=user.id, step=mode
            )
            await self._client.send_message(
                "Search partner/agent by username, code, referral code, or Telegram ID.",
                chat_id=chat_id,
            )
        elif mode == "set" and len(callback.parts) > 4:
            partner_id = int(callback.parts[4])
            await assign_partner(
                db,
                admin_telegram_id=identity.telegram_id,
                admin_user_id=identity.user_id,
                user=user,
                partner_id=partner_id,
            )
            await db.commit()
            await self._show_access(db, chat_id, user.id)
        else:
            raise ValueError("Invalid partner action.")

    async def _handle_access_callback(
        self,
        db: AsyncSession,
        identity: AdminIdentity,
        chat_id: str,
        callback: AdminCallback,
    ) -> None:
        if callback.parts[2] == "t":
            user_id = int_part(callback, 3)
            module = callback.parts[4] if len(callback.parts) > 4 else ""
            user = await get_user(db, user_id or 0)
            if not user:
                raise ValueError("User not found.")
            await toggle_access_module(
                db,
                admin_telegram_id=identity.telegram_id,
                admin_user_id=identity.user_id,
                user=user,
                module=module,
            )
            await db.commit()
            await self._client.send_message("✅ Saved successfully.", chat_id=chat_id)
            await self._show_access(db, chat_id, user.id)
        elif callback.parts[2] == "reset":
            user_id = int_part(callback, 3)
            await reset_access_defaults(db, user_id or 0)
            await db.commit()
            await self._client.send_message("✅ Saved successfully.", chat_id=chat_id)
            await self._show_access(db, chat_id, user_id or 0)

    async def _handle_risk_callback(
        self,
        db: AsyncSession,
        identity: AdminIdentity,
        chat_id: str,
        callback: AdminCallback,
    ) -> None:
        if len(callback.parts) == 3:
            user_id = int_part(callback, 2)
            risk = await get_or_create_risk_settings(db, user_id or 0)
            await self._client.send_message(
                _risk_text(risk), chat_id=chat_id, reply_markup=risk_keyboard(user_id or 0, risk)
            )
            return
        if callback.parts[2] == "set":
            user_id = int_part(callback, 3)
            setting = callback.parts[4] if len(callback.parts) > 4 else ""
            self._sessions.start(
                identity.telegram_id, "risk_set", target_user_id=user_id, step=setting
            )
            await self._client.send_message("Enter new value:", chat_id=chat_id)
        elif callback.parts[2] == "mode":
            user_id = int_part(callback, 3)
            mode_kind = callback.parts[4] if len(callback.parts) > 4 else ""
            if mode_kind == "signal":
                rows = [
                    [("Conservative", f"adm:risk:val:{user_id}:signal_mode:conservative")],
                    [("Balanced", f"adm:risk:val:{user_id}:signal_mode:balanced")],
                    [("Aggressive", f"adm:risk:val:{user_id}:signal_mode:aggressive")],
                ]
            else:
                rows = [
                    [("Paper Only", f"adm:risk:val:{user_id}:trade_mode:paper")],
                    [("Signal Only", f"adm:risk:val:{user_id}:trade_mode:signal_only")],
                    [("One-Click Trade", f"adm:risk:val:{user_id}:trade_mode:one_click_trade")],
                    [("AutoTrade", f"adm:risk:val:{user_id}:trade_mode:autotrade")],
                ]
            await self._client.send_message(
                "Select mode:", chat_id=chat_id, reply_markup=keyboard(rows)
            )
        elif callback.parts[2] == "val":
            user_id = int_part(callback, 3)
            setting = callback.parts[4]
            value = callback.parts[5]
            user = await get_user(db, user_id or 0)
            if not user:
                raise ValueError("User not found.")
            risk = await set_risk_setting(db, user, setting, value)
            await write_admin_audit_log(
                db,
                admin_telegram_id=identity.telegram_id,
                admin_user_id=identity.user_id,
                action="user.risk.update",
                target_user_id=user.id,
                after_value=risk_snapshot(risk),
                metadata={"setting": setting},
            )
            await db.commit()
            await self._client.send_message("✅ Saved successfully.", chat_id=chat_id)

    async def _handle_confirm_callback(
        self,
        db: AsyncSession,
        identity: AdminIdentity,
        chat_id: str,
        callback: AdminCallback,
    ) -> None:
        action = callback.parts[2]
        user_id = int_part(callback, 3)
        reason = REASONS.get(callback.parts[4] if len(callback.parts) > 4 else "none", "Other")
        user = await get_user(db, user_id or 0)
        if not user:
            raise ValueError("User not found.")
        if action == "reject":
            await reject_user(
                db,
                admin_telegram_id=identity.telegram_id,
                admin_user_id=identity.user_id,
                user=user,
                reason=reason,
            )
            await db.commit()
            await self._notify_rejected(user, reason)
        elif action == "suspend":
            await suspend_user(
                db,
                admin_telegram_id=identity.telegram_id,
                admin_user_id=identity.user_id,
                user=user,
                reason=reason,
            )
            await db.commit()
            await self._notify_suspended(user, reason)
        elif action == "unsuspend":
            await unsuspend_user(
                db,
                admin_telegram_id=identity.telegram_id,
                admin_user_id=identity.user_id,
                user=user,
            )
            await db.commit()
        elif action == "role_admin":
            await set_user_role(
                db,
                admin_telegram_id=identity.telegram_id,
                admin_user_id=identity.user_id,
                user=user,
                role="admin",
            )
            access = await get_or_create_access_settings(db, user.id)
            access.admin_panel_access = True
            await db.commit()
        else:
            raise ValueError("Invalid confirmation action.")
        await self._client.send_message("✅ Saved successfully.", chat_id=chat_id)
        await self._show_user(db, chat_id, user)

    async def _handle_settings_callback(
        self,
        db: AsyncSession,
        identity: AdminIdentity,
        chat_id: str,
        callback: AdminCallback,
    ) -> None:
        if callback.parts[1] == "set_add_symbol":
            self._sessions.start(identity.telegram_id, "settings_add_symbol")
            await self._client.send_message("Enter symbol to add:", chat_id=chat_id)
            return
        if callback.parts[1] == "set_remove_symbol":
            self._sessions.start(identity.telegram_id, "settings_remove_symbol")
            await self._client.send_message("Enter symbol to remove:", chat_id=chat_id)
            return
        if callback.parts[1] == "set_reset_symbols":
            await update_admin_setting(
                db,
                admin_telegram_id=identity.telegram_id,
                admin_user_id=identity.user_id,
                key="allowed_symbols",
                value=DEFAULT_SYSTEM_SETTINGS["allowed_symbols"],
            )
            await db.commit()
            await self._client.send_message("✅ Saved successfully.", chat_id=chat_id)
            return

        key = callback.parts[2]
        if key == "allowed_symbols":
            current = await get_admin_setting(db, key)
            symbols = current.get("symbols") or []
            await self._client.send_message(
                f"<b>Allowed Symbols</b>\n{html_escape(', '.join(symbols))}",
                chat_id=chat_id,
                reply_markup=keyboard(
                    [
                        [
                            ("Add Symbol", "adm:set_add_symbol"),
                            ("Remove Symbol", "adm:set_remove_symbol"),
                        ],
                        [("Reset Default Symbols", "adm:set_reset_symbols")],
                        [("🏠 Admin Home", "adm:home")],
                    ]
                ),
            )
        else:
            value = await get_admin_setting(db, key)
            await self._client.send_message(
                f"<b>{html_escape(key)}</b>\n{html_escape(value)}",
                chat_id=chat_id,
                reply_markup=settings_keyboard(),
            )

    async def _begin_setting_edit(
        self, identity: AdminIdentity, chat_id: str, group_code: str, field_code: str
    ) -> None:
        mapping = SETTING_FIELDS.get((group_code, field_code))
        if mapping is None:
            raise ValueError("Unknown setting.")
        group, field, value_type = mapping
        self._sessions.start(
            identity.telegram_id,
            "setting_set",
            step=f"{group_code}:{field_code}",
        )
        hint = (
            "true/false"
            if value_type == "bool"
            else "text"
            if value_type == "str"
            else "number, or none if allowed"
        )
        await self._client.send_message(
            f"Enter new value for {html_escape(group)}.{html_escape(field)} ({hint}):",
            chat_id=chat_id,
        )

    async def _toggle_config_value(
        self,
        db: AsyncSession,
        identity: AdminIdentity,
        chat_id: str,
        group_code: str,
        field_code: str,
    ) -> None:
        mapping = SETTING_FIELDS.get((group_code, field_code))
        if mapping is None or mapping[2] != "bool":
            raise ValueError("Unknown toggle setting.")
        group, field, _value_type = mapping
        current = dict(await get_admin_setting(db, group))
        current[field] = not bool(current.get(field))
        await update_admin_setting(
            db,
            admin_telegram_id=identity.telegram_id,
            admin_user_id=identity.user_id,
            key=group,
            value=current,
        )
        await db.commit()
        await self._client.send_message("✅ Setting saved.", chat_id=chat_id)
        await self._show_completion_settings(db, chat_id)

    async def _set_config_value(
        self,
        db: AsyncSession,
        identity: AdminIdentity,
        group_code: str,
        field_code: str,
        raw_value: str,
    ) -> None:
        mapping = SETTING_FIELDS.get((group_code, field_code))
        if mapping is None:
            raise ValueError("Unknown setting.")
        group, field, value_type = mapping
        current = dict(await get_admin_setting(db, group))
        current[field] = _coerce_setting_value(raw_value, value_type)
        await update_admin_setting(
            db,
            admin_telegram_id=identity.telegram_id,
            admin_user_id=identity.user_id,
            key=group,
            value=current,
        )

    async def _show_completion_settings(self, db: AsyncSession, chat_id: str) -> None:
        signal_delivery = await get_admin_setting(db, "signal_delivery")
        signal_limits = await get_admin_setting(db, "signal_limits")
        risk_limits = await get_admin_setting(db, "risk_limits")
        maintenance = await get_admin_setting(db, "maintenance_mode")
        text = (
            "<b>Current Settings</b>\n\n"
            f"Signal delivery: {html_escape(signal_delivery.get('enabled'))}\n"
            f"Daily limit: {html_escape(signal_limits.get('daily_signal_limit'))}\n"
            f"One trade/account: {html_escape(signal_limits.get('one_active_trade_per_account'))}\n"
            f"Leverage: {html_escape(risk_limits.get('min_leverage'))}-"
            f"{html_escape(risk_limits.get('max_leverage'))}x\n"
            f"Maintenance: {html_escape(maintenance.get('enabled'))}"
        )
        await self._client.send_message(
            text, chat_id=chat_id, reply_markup=completion_settings_keyboard()
        )

    async def _show_signal_settings(self, db: AsyncSession, chat_id: str) -> None:
        signal_delivery = await get_admin_setting(db, "signal_delivery")
        signal_limits = await get_admin_setting(db, "signal_limits")
        provider_modes = await get_admin_setting(db, "provider_modes")
        text = (
            "<b>Signal Settings</b>\n\n"
            f"Delivery enabled: {html_escape(signal_delivery.get('enabled'))}\n"
            f"Daily limit: {html_escape(signal_limits.get('daily_signal_limit'))}\n"
            f"One active trade/account: "
            f"{html_escape(signal_limits.get('one_active_trade_per_account'))}\n"
            f"Cooldown minutes: {html_escape(signal_limits.get('signal_cooldown_minutes'))}\n"
            f"Mock signal mode: {html_escape(provider_modes.get('mock_signal_mode'))}"
        )
        rows = [
            [("Toggle Delivery", "adm:settoggle:sd:en")],
            [("Daily Limit", "adm:setfield:sl:daily"), ("Cooldown", "adm:setfield:sl:cool")],
            [("Toggle One Trade/Account", "adm:settoggle:sl:one")],
            [("Toggle Mock Signals", "adm:settoggle:pm:sigmock")],
            [("Manual Signal", "adm:manual")],
            [("🏠 Admin Home", "adm:home")],
        ]
        await self._client.send_message(text, chat_id=chat_id, reply_markup=keyboard(rows))

    async def _show_risk_limits(self, db: AsyncSession, chat_id: str) -> None:
        risk_limits = await get_admin_setting(db, "risk_limits")
        text = (
            "<b>Risk Limits</b>\n\n"
            f"Min leverage: {html_escape(risk_limits.get('min_leverage'))}\n"
            f"Max leverage: {html_escape(risk_limits.get('max_leverage'))}\n"
            f"Max exposure: {html_escape(risk_limits.get('max_trade_amount_after_leverage'))}\n"
            f"Max margin %: {html_escape(risk_limits.get('max_margin_percent'))}\n"
            f"Min balance: {html_escape(risk_limits.get('min_account_balance'))}\n"
            f"Max trades/user: {html_escape(risk_limits.get('max_active_trades_per_user'))}\n"
            f"Max trades/account: {html_escape(risk_limits.get('max_active_trades_per_account'))}"
        )
        rows = [
            [("Min Lev", "adm:setfield:rl:minlev"), ("Max Lev", "adm:setfield:rl:maxlev")],
            [
                ("Max Exposure", "adm:setfield:rl:maxexp"),
                ("Max Margin %", "adm:setfield:rl:margin"),
            ],
            [("Min Balance", "adm:setfield:rl:minbal")],
            [("Max Trades/User", "adm:setfield:rl:maxuser")],
            [("Max Trades/Account", "adm:setfield:rl:maxacct")],
            [("🏠 Admin Home", "adm:home")],
        ]
        await self._client.send_message(text, chat_id=chat_id, reply_markup=keyboard(rows))

    async def _show_bot_settings(self, db: AsyncSession, chat_id: str) -> None:
        maintenance = await get_admin_setting(db, "maintenance_mode")
        provider_modes = await get_admin_setting(db, "provider_modes")
        support = await get_admin_setting(db, "support")
        disclaimer = await get_admin_setting(db, "disclaimer")
        text = (
            "<b>Bot Settings</b>\n\n"
            f"Maintenance mode: {html_escape(maintenance.get('enabled'))}\n"
            f"Mock market data: {html_escape(provider_modes.get('mock_market_data_mode'))}\n"
            f"Support text: {html_escape(support.get('contact_text'))}\n"
            f"Disclaimer: {html_escape(disclaimer.get('text'))}"
        )
        rows = [
            [("Toggle Maintenance", "adm:settoggle:mm:en")],
            [("Toggle Mock Market Data", "adm:settoggle:pm:mktmock")],
            [("Support Text", "adm:setfield:sp:text")],
            [("Disclaimer Text", "adm:setfield:dc:text")],
            [("🏠 Admin Home", "adm:home")],
        ]
        await self._client.send_message(text, chat_id=chat_id, reply_markup=keyboard(rows))

    async def _send_broadcast(
        self, db: AsyncSession, identity: AdminIdentity, chat_id: str
    ) -> None:
        session = self._sessions.get(identity.telegram_id)
        if not session or session.current_flow != "broadcast":
            raise ValueError("No broadcast pending.")
        message = str(session.temp_data.get("message") or "")
        users = list(
            (
                await db.scalars(
                    select(User).where(User.status == "approved", User.telegram_id.is_not(None))
                )
            ).all()
        )
        sent = 0
        for user in users:
            if user.telegram_id:
                await self._client.send_message(message, chat_id=str(user.telegram_id))
                sent += 1
        db.add(
            BotEvent(
                event_type="broadcast.sent",
                severity="info",
                message=f"Broadcast sent to {sent} users.",
                payload={"sent": sent},
            )
        )
        await write_admin_audit_log(
            db,
            admin_telegram_id=identity.telegram_id,
            admin_user_id=identity.user_id,
            action="broadcast.send",
            metadata={"sent": sent},
        )
        await db.commit()
        self._sessions.clear(identity.telegram_id)
        await self._client.send_message(f"✅ Broadcast sent to {sent} users.", chat_id=chat_id)

    async def _show_logs(self, db: AsyncSession, chat_id: str, kind: str) -> None:
        if kind == "events":
            rows = list(
                (
                    await db.scalars(
                        select(BotEvent).order_by(BotEvent.created_at.desc()).limit(10)
                    )
                ).all()
            )
            lines = ["<b>Recent Bot Events</b>"] + [
                f"{html_escape(row.event_type)}: {html_escape(row.message)}" for row in rows
            ]
        elif kind == "admin":
            rows = list(
                (
                    await db.scalars(
                        select(AdminAuditLog)
                        .order_by(AdminAuditLog.created_at.desc())
                        .limit(10)
                    )
                ).all()
            )
            lines = ["<b>Recent Admin Actions</b>"] + [
                f"{html_escape(row.action)} target={html_escape(row.target_user_id or '-')}"
                for row in rows
            ]
        elif kind == "signals":
            rows = list(
                (
                    await db.scalars(
                        select(SignalDeliveryLog)
                        .order_by(SignalDeliveryLog.created_at.desc())
                        .limit(10)
                    )
                ).all()
            )
            lines = ["<b>Signal Deliveries</b>"] + [
                f"signal={row.signal_id} user={row.user_id} {html_escape(row.status)}"
                for row in rows
            ]
        elif kind == "trades":
            rows = list(
                (
                    await db.scalars(select(Trade).order_by(Trade.updated_at.desc()).limit(10))
                ).all()
            )
            lines = ["<b>Trade Results</b>"] + [
                f"#{row.id} {html_escape(row.symbol)} {html_escape(row.status)}"
                for row in rows
            ]
        else:
            raise ValueError("Unknown log type.")
        await self._client.send_message(
            "\n".join(lines), chat_id=chat_id, reply_markup=logs_keyboard()
        )

    async def _handle_manual_signal_input(
        self,
        db: AsyncSession,
        identity: AdminIdentity,
        chat_id: str,
        text: str,
        session: Any,
    ) -> None:
        steps = ["symbol", "side", "entry", "sl", "tp1", "tp2", "tp3", "lev", "risk", "expiry"]
        prompts = {
            "side": "Enter side: LONG or SHORT.",
            "entry": "Enter entry price.",
            "sl": "Enter stop loss.",
            "tp1": "Enter TP1.",
            "tp2": "Enter TP2.",
            "tp3": "Enter TP3.",
            "lev": "Enter suggested leverage.",
            "risk": "Enter risk percentage.",
            "expiry": "Enter expiry minutes or ISO date/time.",
        }
        step = session.step
        if step == "symbol":
            session.temp_data["symbol"] = text.strip().upper()
        elif step == "side":
            side = text.strip().upper()
            if side not in {"LONG", "SHORT"}:
                await self._client.send_message("Side must be LONG or SHORT.", chat_id=chat_id)
                return
            session.temp_data["side"] = side
        elif step in {"entry", "sl", "tp1", "tp2", "tp3", "risk"}:
            session.temp_data[step] = _parse_decimal(text)
        elif step == "lev":
            if not text.strip().isdigit() or int(text.strip()) <= 0:
                await self._client.send_message(
                    "Leverage must be a positive integer.", chat_id=chat_id
                )
                return
            session.temp_data["lev"] = int(text.strip())
        elif step == "expiry":
            session.temp_data["expiry"] = _parse_expiry(text)
        current_index = steps.index(step)
        if current_index < len(steps) - 1:
            session.step = steps[current_index + 1]
            await self._client.send_message(prompts[session.step], chat_id=chat_id)
            return
        data = session.temp_data
        signal = await create_manual_signal(
            db,
            symbol=data["symbol"],
            side=data["side"],
            entry_price=data["entry"],
            stop_loss=data["sl"],
            tp1=data["tp1"],
            tp2=data["tp2"],
            tp3=data["tp3"],
            suggested_leverage=data["lev"],
            risk_percentage=data["risk"],
            expires_at=data["expiry"],
            created_by_admin_id=identity.user_id,
        )
        await write_admin_audit_log(
            db,
            admin_telegram_id=identity.telegram_id,
            admin_user_id=identity.user_id,
            action="manual_signal.create",
            metadata={"signal_id": signal.id, "symbol": signal.symbol},
        )
        await db.commit()
        self._sessions.clear(identity.telegram_id)
        await self._client.send_message(
            f"✅ Manual signal #{signal.id} created for {html_escape(signal.symbol)}.",
            chat_id=chat_id,
        )

    async def _show_home(self, chat_id: str) -> None:
        await self._client.send_message(
            "<b>Bonus Hunter Admin Panel</b>\n\nChoose an action:",
            chat_id=chat_id,
            reply_markup=admin_home_keyboard(),
        )

    async def _show_users(self, db: AsyncSession, chat_id: str) -> None:
        users = await list_users(db)
        await self._client.send_message(
            "<b>User List</b>", chat_id=chat_id, reply_markup=users_list_keyboard(users)
        )

    async def _show_pending(self, db: AsyncSession, chat_id: str) -> None:
        users = await list_pending_users(db)
        text = "<b>Pending Users</b>" if users else "<b>Pending Users</b>\nNo pending users."
        await self._client.send_message(
            text, chat_id=chat_id, reply_markup=pending_users_keyboard(users)
        )

    async def _show_search_results(self, chat_id: str, users: list[User]) -> None:
        if not users:
            await self._client.send_message(
                "No matching users.", chat_id=chat_id, reply_markup=admin_home_keyboard()
            )
            return
        await self._client.send_message(
            "<b>Search Results</b>", chat_id=chat_id, reply_markup=users_list_keyboard(users)
        )

    async def _show_user(self, db: AsyncSession, chat_id: str, user: User) -> None:
        access = await get_or_create_access_settings(db, user.id)
        text = _user_text(user, access)
        await self._client.send_message(
            text, chat_id=chat_id, reply_markup=user_actions_keyboard(user)
        )

    async def _show_user_accounts(self, db: AsyncSession, chat_id: str, user: User) -> None:
        accounts = list(
            (
                await db.scalars(
                    select(TradingAccount)
                    .where(TradingAccount.user_id == user.id, TradingAccount.status != "deleted")
                    .order_by(TradingAccount.created_at.desc())
                )
            ).all()
        )
        if not accounts:
            text = "<b>User Accounts</b>\nNo accounts."
        else:
            lines = ["<b>User Accounts</b>"]
            for account in accounts[:10]:
                lines.append(
                    f"\n{html_escape(account.account_name)} ({html_escape(account.status)})\n"
                    f"Balance: {html_escape(account.current_balance)} USDT\n"
                    f"Leverage: {account.leverage}x\n"
                    "Max exposure: "
                    f"{html_escape(account.max_trade_amount_after_leverage)} USDT"
                )
            text = "\n".join(lines)
        await self._client.send_message(
            text, chat_id=chat_id, reply_markup=user_actions_keyboard(user)
        )

    async def _show_user_trades(self, db: AsyncSession, chat_id: str, user: User) -> None:
        trades = list(
            (
                await db.scalars(
                    select(Trade)
                    .where(Trade.user_id == user.id)
                    .order_by(Trade.created_at.desc())
                    .limit(10)
                )
            ).all()
        )
        if not trades:
            text = "<b>User Trades</b>\nNo trades."
        else:
            lines = ["<b>User Trades</b>"]
            for trade in trades:
                lines.append(
                    f"\n#{trade.id} {html_escape(trade.symbol)} {html_escape(trade.side)}\n"
                    f"Status: {html_escape(trade.status)}\n"
                    f"Entry: {html_escape(trade.entry_price)} SL: {html_escape(trade.stop_loss)}"
                )
            text = "\n".join(lines)
        await self._client.send_message(
            text, chat_id=chat_id, reply_markup=user_actions_keyboard(user)
        )

    async def _show_user_balance_history(
        self, db: AsyncSession, chat_id: str, user: User
    ) -> None:
        entries = list(
            (
                await db.scalars(
                    select(BalanceHistory)
                    .where(BalanceHistory.user_id == user.id)
                    .order_by(BalanceHistory.created_at.desc())
                    .limit(10)
                )
            ).all()
        )
        if not entries:
            text = "<b>Balance History</b>\nNo balance updates."
        else:
            lines = ["<b>Balance History</b>"]
            for entry in entries:
                lines.append(
                    f"\nAccount #{entry.account_id}: {html_escape(entry.old_balance)} → "
                    f"{html_escape(entry.new_balance)}\n"
                    f"Reason: {html_escape(entry.reason)}"
                )
            text = "\n".join(lines)
        await self._client.send_message(
            text, chat_id=chat_id, reply_markup=user_actions_keyboard(user)
        )

    async def _show_access(self, db: AsyncSession, chat_id: str, user_id: int) -> None:
        access = await get_or_create_access_settings(db, user_id)
        await self._client.send_message(
            "<b>User Access Modules</b>",
            chat_id=chat_id,
            reply_markup=access_keyboard(user_id, access),
        )

    async def _notify_approved(self, db: AsyncSession, user: User) -> None:
        if user.telegram_id:
            await self._client.send_message(
                "✅ Your Bonus Hunter access has been approved.\n\n"
                "You can now access your dashboard:\n"
                "https://my.cryptomentor.id",
                chat_id=str(user.telegram_id),
            )
        if user.assigned_partner_id:
            partner = await get_user(db, user.assigned_partner_id)
            if partner and partner.telegram_id:
                user_label = html_escape(user.telegram_username or user.display_name or user.id)
                await self._client.send_message(
                    "A user under your referral has been approved.\n\n"
                    f"User: {user_label}\n"
                    f"Telegram: {html_escape(user.telegram_id)}\n"
                    f"Bitunix UID: {html_escape(user.bitunix_uid or '-')}",
                    chat_id=str(partner.telegram_id),
                )

    async def _notify_rejected(self, user: User, reason: str) -> None:
        if user.telegram_id:
            await self._client.send_message(
                "Your Bonus Hunter access request was not approved.\n\n"
                f"Reason:\n{html_escape(reason)}\n\n"
                "Please contact support if you believe this is a mistake.",
                chat_id=str(user.telegram_id),
            )

    async def _notify_suspended(self, user: User, reason: str) -> None:
        if user.telegram_id:
            await self._client.send_message(
                "Your Bonus Hunter access has been temporarily suspended.\n\n"
                f"Reason:\n{html_escape(reason)}\n\n"
                "Please contact support.",
                chat_id=str(user.telegram_id),
            )


def _user_text(user: User, access: Any) -> str:
    telegram = html_escape("@" + user.telegram_username if user.telegram_username else "-")
    modules = (
        ", ".join(
            name
            for name, enabled in {
                "dashboard": access.dashboard_access,
                "signals": access.signal_access,
                "autotrade": access.autotrade_access,
                "alerts": access.telegram_alerts,
            }.items()
            if enabled
        )
        or "none"
    )
    return (
        "<b>User Details</b>\n\n"
        f"Name: {html_escape(user.display_name or '-')}\n"
        f"Telegram: {telegram}\n"
        f"Telegram ID: {html_escape(user.telegram_id or '-')}\n"
        f"Bitunix UID: {html_escape(user.bitunix_uid or '-')}\n"
        f"Referral Code: {html_escape(user.referral_code or '-')}\n"
        f"Partner: {html_escape(user.assigned_partner_id or '-')}\n"
        f"Status: {html_escape(user.status)}\n"
        f"Role: {html_escape(user.role)}\n"
        f"Subscription Expires: {html_escape(user.subscription_expires_at or '-')}\n"
        f"Daily Signals: {html_escape(user.daily_signal_count)}\n"
        f"Last Seen: {html_escape(user.last_seen_at or '-')}\n"
        f"Access: {html_escape(modules)}\n"
        f"Created At: {html_escape(user.created_at.isoformat() if user.created_at else '-')}"
    )


def _risk_text(risk: Any) -> str:
    return (
        "<b>User Risk Settings</b>\n\n"
        f"Risk %: {html_escape(risk.risk_per_trade_percent)}\n"
        f"Daily Loss %: {html_escape(risk.max_daily_loss_percent)}\n"
        f"Max Positions: {html_escape(risk.max_open_positions)}\n"
        f"Signal Mode: {html_escape(risk.signal_mode)}\n"
        f"Trade Mode: {html_escape(risk.trade_mode)}"
    )


def _coerce_setting_value(raw_value: str, value_type: str) -> object:
    cleaned = raw_value.strip()
    if value_type == "str":
        if not cleaned:
            raise ValueError("Text settings cannot be empty.")
        return cleaned
    if value_type == "bool":
        if cleaned.lower() in {"true", "yes", "1", "on"}:
            return True
        if cleaned.lower() in {"false", "no", "0", "off"}:
            return False
        raise ValueError("Boolean settings require true or false.")
    if value_type == "int":
        if not cleaned.isdigit():
            raise ValueError("Integer settings require a whole number.")
        return int(cleaned)
    if value_type == "decimal_or_none" and cleaned.lower() in {"none", "clear", "null"}:
        return None
    if value_type in {"decimal", "decimal_or_none"}:
        return float(_parse_decimal(cleaned))
    return cleaned


def _parse_decimal(value: str) -> Decimal:
    try:
        numeric = Decimal(value.strip().replace(",", ""))
    except (InvalidOperation, AttributeError):
        raise ValueError("Value must be numeric.") from None
    if numeric <= 0:
        raise ValueError("Value must be greater than 0.")
    return numeric


def _parse_expiry(value: str) -> datetime:
    cleaned = value.strip()
    if cleaned.isdigit():
        return datetime.now(UTC) + timedelta(minutes=int(cleaned))
    try:
        expires_at = datetime.fromisoformat(cleaned)
    except ValueError:
        raise ValueError("Expiry must be minutes or ISO date/time.") from None
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return expires_at
