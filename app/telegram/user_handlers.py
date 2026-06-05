from collections.abc import Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import BotEvent, Signal, User
from app.services.account_service import (
    create_account,
    delete_account,
    get_account,
    list_user_accounts,
    parse_positive_decimal,
    parse_positive_int,
    recent_balance_history,
    update_account,
    update_balance,
)
from app.services.notification_service import (
    format_access_request_text,
    format_account_detail,
    format_account_review,
    format_main_menu_text,
    format_signal_offer,
    format_trade_detail,
    get_disclaimer_text,
)
from app.services.trade_service import create_trade_from_signal, get_trade, list_active_trades
from app.services.user_signal_service import (
    ExistingSignalProvider,
    MockSignalProvider,
    SignalProvider,
    get_signal_for_account,
    log_signal_delivery,
)
from app.services.users import access_message, get_or_create_user_from_telegram, is_user_active
from app.telegram.client import TelegramClient
from app.telegram.user_keyboards import (
    access_request_keyboard,
    account_choice_keyboard,
    account_detail_keyboard,
    account_edit_keyboard,
    account_list_keyboard,
    account_review_keyboard,
    cancel_keyboard,
    main_menu_keyboard,
    signal_offer_keyboard,
    trade_list_keyboard,
)
from app.telegram.user_sessions import UserSession, UserSessionStore
from app.utils.html import html_escape

AdminIdsProvider = Callable[[], set[int]]


class UserBotController:
    def __init__(
        self,
        *,
        client: TelegramClient,
        session_factory: async_sessionmaker[AsyncSession],
        admin_ids_provider: AdminIdsProvider,
        signal_provider: SignalProvider | None = None,
    ) -> None:
        self._client = client
        self._session_factory = session_factory
        self._admin_ids_provider = admin_ids_provider
        self._signal_provider = signal_provider or ExistingSignalProvider()
        self._sessions = UserSessionStore()
        self._last_signal_offers: dict[tuple[int, int], int] = {}

    def has_session(self, telegram_id: int) -> bool:
        return self._sessions.get(telegram_id) is not None

    async def handle_message(self, message: dict[str, Any]) -> None:
        from_user = message.get("from") or {}
        telegram_id = int(from_user.get("id") or 0)
        chat_id = str((message.get("chat") or {}).get("id") or telegram_id)
        text = str(message.get("text") or "").strip()
        if not telegram_id:
            return
        async with self._session_factory() as db:
            user, created = await get_or_create_user_from_telegram(
                db,
                telegram_id=telegram_id,
                username=from_user.get("username"),
                first_name=from_user.get("first_name"),
                last_name=from_user.get("last_name"),
            )
            await db.commit()
            if created:
                await self._notify_admins_new_user(user)
        if text.lower() == "/start":
            await self._show_start(chat_id, telegram_id)
            return
        session = self._sessions.get(telegram_id)
        if session:
            await self._handle_session_input(chat_id, telegram_id, text, session)
        elif text:
            await self._show_start(chat_id, telegram_id)

    async def handle_callback(self, callback_query: dict[str, Any]) -> None:
        from_user = callback_query.get("from") or {}
        telegram_id = int(from_user.get("id") or 0)
        message = callback_query.get("message") or {}
        chat_id = str((message.get("chat") or {}).get("id") or telegram_id)
        data = str(callback_query.get("data") or "")
        callback_id = str(callback_query.get("id") or "")
        if callback_id:
            await self._client.answer_callback_query(callback_id)
        if not data.startswith("user:") or len(data.encode("utf-8")) > 64:
            await self._client.send_message("Invalid action.", chat_id=chat_id)
            return
        async with self._session_factory() as db:
            user = await self._get_user_for_action(db, telegram_id)
            if user is None:
                await self._client.send_message(
                    await format_access_request_text(db),
                    chat_id=chat_id,
                    reply_markup=access_request_keyboard(),
                )
                await db.commit()
                return
            if data == "user:main":
                self._sessions.clear(telegram_id)
                await self._send_main_or_access(db, chat_id, user)
                await db.commit()
                return
            if data == "user:help":
                await self._send_help(db, chat_id, user)
                await db.commit()
                return
            if not is_user_active(user):
                await self._client.send_message(
                    access_message(user),
                    chat_id=chat_id,
                    reply_markup=access_request_keyboard(),
                )
                await db.commit()
                return
            await self._handle_authorized_callback(db, user, chat_id, telegram_id, data)
            await db.commit()

    async def _show_start(self, chat_id: str, telegram_id: int) -> None:
        async with self._session_factory() as db:
            user = await self._get_user_for_action(db, telegram_id)
            if user is None:
                await self._client.send_message(
                    await format_access_request_text(db),
                    chat_id=chat_id,
                    reply_markup=access_request_keyboard(),
                )
                await db.commit()
                return
            await self._send_main_or_access(db, chat_id, user)
            await db.commit()

    async def _send_main_or_access(self, db: AsyncSession, chat_id: str, user: User) -> None:
        if is_user_active(user):
            await self._client.send_message(
                await format_main_menu_text(db),
                chat_id=chat_id,
                reply_markup=main_menu_keyboard(),
            )
        else:
            await self._client.send_message(
                access_message(user),
                chat_id=chat_id,
                reply_markup=access_request_keyboard(),
            )

    async def _handle_authorized_callback(
        self, db: AsyncSession, user: User, chat_id: str, telegram_id: int, data: str
    ) -> None:
        parts = data.split(":")
        if parts == ["user", "add_account"]:
            self._sessions.start(telegram_id, "add_account", step="name")
            await self._client.send_message(
                "Enter account name.", chat_id=chat_id, reply_markup=cancel_keyboard()
            )
        elif parts[:2] == ["user", "lev"] and len(parts) == 3:
            session = self._sessions.get(telegram_id)
            if not session or session.current_flow != "add_account" or session.step != "leverage":
                await self._client.send_message("No leverage step in progress.", chat_id=chat_id)
                return
            session.temp_data["leverage"] = parse_positive_int(parts[2], "Leverage")
            session.step = "max_trade_amount"
            await self._client.send_message(
                "Enter max trade amount after leverage.",
                chat_id=chat_id,
                reply_markup=cancel_keyboard(),
            )
        elif parts == ["user", "accounts"]:
            await self._show_accounts(db, user, chat_id)
        elif parts[:3] == ["user", "account", "view"] and len(parts) == 4:
            await self._show_account(db, user, chat_id, int(parts[3]))
        elif parts[:3] == ["user", "account", "edit"] and len(parts) == 4:
            account = await get_account(db, user_id=user.id, account_id=int(parts[3]))
            if account is None:
                await self._client.send_message("Account not found.", chat_id=chat_id)
                return
            await self._client.send_message(
                "Choose field to edit.",
                chat_id=chat_id,
                reply_markup=account_edit_keyboard(account.id),
            )
        elif parts[:3] == ["user", "account", "editfield"] and len(parts) == 5:
            account = await get_account(db, user_id=user.id, account_id=int(parts[3]))
            if account is None:
                await self._client.send_message("Account not found.", chat_id=chat_id)
                return
            field = parts[4]
            labels = {
                "name": "new account name",
                "balance": "new current balance",
                "leverage": "new leverage",
                "max": "new max trade amount after leverage",
            }
            self._sessions.start(
                telegram_id,
                "edit_account",
                step=field,
                target_account_id=account.id,
            )
            await self._client.send_message(
                f"Enter {labels.get(field, 'new value')}.",
                chat_id=chat_id,
                reply_markup=cancel_keyboard(),
            )
        elif parts[:3] == ["user", "account", "delete"] and len(parts) == 4:
            await self._client.send_message(
                "Delete this account? This cannot be undone.",
                chat_id=chat_id,
                reply_markup={"inline_keyboard": [[
                    {"text": "Yes, delete", "callback_data": f"user:account:delok:{parts[3]}"},
                    {"text": "Cancel", "callback_data": f"user:account:view:{parts[3]}"},
                ]]},
            )
        elif parts[:3] == ["user", "account", "delok"] and len(parts) == 4:
            account = await get_account(db, user_id=user.id, account_id=int(parts[3]))
            if account:
                await delete_account(db, account)
            await self._client.send_message(
                "Account deleted.", chat_id=chat_id, reply_markup=main_menu_keyboard()
            )
        elif parts[:3] == ["user", "account", "save"]:
            await self._save_account_from_session(db, user, chat_id, telegram_id)
        elif parts[:3] == ["user", "signal", "new"]:
            await self._choose_signal_account(db, user, chat_id)
        elif parts[:3] == ["user", "signal", "account"] and len(parts) == 4:
            await self._offer_signal(db, user, chat_id, int(parts[3]))
        elif parts[:3] == ["user", "signal", "follow"] and len(parts) == 5:
            await self._follow_signal(db, user, chat_id, int(parts[3]), int(parts[4]))
        elif parts[:3] == ["user", "signal", "skip"] and len(parts) in {4, 5}:
            signal = await db.get(Signal, int(parts[3]))
            account_id = (
                int(parts[4])
                if len(parts) == 5
                else self._find_offered_account(user.id, int(parts[3]))
            )
            account = (
                await get_account(db, user_id=user.id, account_id=account_id)
                if account_id is not None
                else None
            )
            if signal and account:
                await log_signal_delivery(
                    db, user=user, account=account, signal=signal, status="skipped"
                )
                db.add(
                    BotEvent(
                        event_type="signal.skipped",
                        severity="info",
                        message=f"Signal {signal.id} skipped by user {user.id}.",
                        payload={
                            "user_id": user.id,
                            "account_id": account.id,
                            "signal_id": signal.id,
                        },
                    )
                )
                self._last_signal_offers.pop((user.id, account.id), None)
            await self._client.send_message(
                "Signal skipped.", chat_id=chat_id, reply_markup=main_menu_keyboard()
            )
        elif parts == ["user", "trades"]:
            await self._show_trades(db, user, chat_id)
        elif parts[:3] == ["user", "trade", "view"] and len(parts) == 4:
            trade = await get_trade(db, user_id=user.id, trade_id=int(parts[3]))
            if trade is None:
                await self._client.send_message("Trade not found.", chat_id=chat_id)
            else:
                await self._client.send_message(format_trade_detail(trade), chat_id=chat_id)
        elif parts == ["user", "balance", "choose"]:
            await self._choose_balance_account(db, user, chat_id)
        elif parts[:3] == ["user", "balance", "update"] and len(parts) in {4, 5}:
            self._sessions.start(
                telegram_id,
                "update_balance",
                step="balance",
                target_account_id=int(parts[3]),
                target_trade_id=int(parts[4]) if len(parts) == 5 else None,
            )
            account = await get_account(db, user_id=user.id, account_id=int(parts[3]))
            name = account.account_name if account else "this account"
            await self._client.send_message(
                f"Enter your new current balance for {html_escape(name)}.",
                chat_id=chat_id,
                reply_markup=cancel_keyboard(),
            )
        elif parts == ["user", "help"]:
            await self._send_help(db, chat_id, user)
        else:
            await self._client.send_message("Unknown action.", chat_id=chat_id)

    async def _send_help(self, db: AsyncSession, chat_id: str, user: User | None) -> None:
        reply_markup = (
            main_menu_keyboard()
            if user and is_user_active(user)
            else access_request_keyboard()
        )
        await self._client.send_message(
            f"<i>{html_escape(await get_disclaimer_text(db))}</i>",
            chat_id=chat_id,
            reply_markup=reply_markup,
        )

    async def _handle_session_input(
        self, chat_id: str, telegram_id: int, text: str, session: UserSession
    ) -> None:
        self._sessions.touch(session)
        async with self._session_factory() as db:
            user = await self._get_user_for_action(db, telegram_id)
            if user is None or not is_user_active(user):
                text = access_message(user) if user else await format_access_request_text(db)
                await self._client.send_message(text, chat_id=chat_id)
                await db.commit()
                return
            try:
                if session.current_flow == "add_account":
                    await self._handle_add_account_input(chat_id, session, text)
                elif session.current_flow == "edit_account":
                    await self._handle_edit_account_input(
                        db, user, chat_id, telegram_id, session, text
                    )
                elif session.current_flow == "update_balance":
                    await self._handle_balance_input(db, user, chat_id, telegram_id, session, text)
                else:
                    self._sessions.clear(telegram_id)
                    await self._send_main_or_access(db, chat_id, user)
            except ValueError as exc:
                await self._client.send_message(
                    str(exc), chat_id=chat_id, reply_markup=cancel_keyboard()
                )
            await db.commit()

    async def _handle_add_account_input(
        self, chat_id: str, session: UserSession, text: str
    ) -> None:
        if session.step == "name":
            session.temp_data["account_name"] = text.strip()
            session.step = "balance"
            await self._client.send_message(
                "Enter total balance.", chat_id=chat_id, reply_markup=cancel_keyboard()
            )
        elif session.step == "balance":
            session.temp_data["current_balance"] = parse_positive_decimal(text, "Balance")
            session.step = "leverage"
            await self._client.send_message(
                "Enter leverage setting.",
                chat_id=chat_id,
                reply_markup={
                    "inline_keyboard": [
                        [{"text": "1x", "callback_data": "user:lev:1"}],
                        [
                            {"text": "5x", "callback_data": "user:lev:5"},
                            {"text": "10x", "callback_data": "user:lev:10"},
                        ],
                        [
                            {"text": "20x", "callback_data": "user:lev:20"},
                            {"text": "50x", "callback_data": "user:lev:50"},
                            {"text": "100x", "callback_data": "user:lev:100"},
                        ],
                        [{"text": "❌ Cancel", "callback_data": "user:main"}],
                    ]
                },
            )
        elif session.step == "leverage":
            session.temp_data["leverage"] = parse_positive_int(text, "Leverage")
            session.step = "max_trade_amount"
            await self._client.send_message(
                "Enter max trade amount after leverage.",
                chat_id=chat_id,
                reply_markup=cancel_keyboard(),
            )
        elif session.step == "max_trade_amount":
            session.temp_data["max_trade_amount_after_leverage"] = parse_positive_decimal(
                text, "Max trade amount"
            )
            session.step = "review"
            await self._client.send_message(
                format_account_review(
                    account_name=session.temp_data["account_name"],
                    balance=session.temp_data["current_balance"],
                    leverage=session.temp_data["leverage"],
                    max_trade_amount=session.temp_data["max_trade_amount_after_leverage"],
                ),
                chat_id=chat_id,
                reply_markup=account_review_keyboard(),
            )

    async def _save_account_from_session(
        self, db: AsyncSession, user: User, chat_id: str, telegram_id: int
    ) -> None:
        session = self._sessions.get(telegram_id)
        if not session or session.current_flow != "add_account" or session.step != "review":
            await self._client.send_message("No account setup in progress.", chat_id=chat_id)
            return
        account = await create_account(
            db,
            user=user,
            account_name=session.temp_data["account_name"],
            current_balance=session.temp_data["current_balance"],
            leverage=session.temp_data["leverage"],
            max_trade_amount_after_leverage=session.temp_data["max_trade_amount_after_leverage"],
        )
        self._sessions.clear(telegram_id)
        db.add(
            BotEvent(
                event_type="account.created",
                severity="info",
                message=f"Account created for user {user.id}.",
                payload={"user_id": user.id, "account_id": account.id},
            )
        )
        await self._client.send_message(
            f"✅ Account {html_escape(account.account_name)} saved successfully.",
            chat_id=chat_id,
            reply_markup={
                "inline_keyboard": [
                    [
                        {
                            "text": f"⚡ Get Signal for {account.account_name}",
                            "callback_data": f"user:signal:account:{account.id}",
                        }
                    ],
                    [
                        {"text": "📊 My Accounts", "callback_data": "user:accounts"},
                        {"text": "🏠 Main Menu", "callback_data": "user:main"},
                    ],
                ]
            },
        )

    async def _handle_balance_input(
        self,
        db: AsyncSession,
        user: User,
        chat_id: str,
        telegram_id: int,
        session: UserSession,
        text: str,
    ) -> None:
        account_id = session.target_account_id
        if account_id is None:
            raise ValueError("Missing account.")
        account = await get_account(db, user_id=user.id, account_id=account_id)
        if account is None:
            raise ValueError("Account not found.")
        old_balance = account.current_balance
        new_balance = parse_positive_decimal(text, "Balance")
        reason = "manual_update"
        if session.target_trade_id is not None:
            trade = await get_trade(db, user_id=user.id, trade_id=session.target_trade_id)
            if trade and trade.status == "sl_hit":
                reason = "after_sl"
            elif trade and trade.status in {"tp1_hit", "tp2_hit", "tp3_hit"}:
                reason = "after_tp"
        await update_balance(
            db,
            account=account,
            new_balance=new_balance,
            reason=reason,
            related_trade_id=session.target_trade_id,
        )
        self._sessions.clear(telegram_id)
        db.add(
            BotEvent(
                event_type="balance.updated",
                severity="info",
                message=f"Balance updated for account {account.id}.",
                payload={
                    "user_id": user.id,
                    "account_id": account.id,
                    "old_balance": str(old_balance),
                    "new_balance": str(new_balance),
                    "reason": reason,
                    "trade_id": session.target_trade_id,
                },
            )
        )
        await self._client.send_message(
            "Balance updated successfully.\n\n"
            f"Account: {html_escape(account.account_name)}\n"
            f"Previous balance: {old_balance} USDT\n"
            f"New balance: {new_balance} USDT",
            chat_id=chat_id,
            reply_markup=main_menu_keyboard(),
        )

    async def _show_accounts(self, db: AsyncSession, user: User, chat_id: str) -> None:
        accounts = await list_user_accounts(db, user.id)
        if not accounts:
            await self._client.send_message(
                "You do not have any saved accounts yet.\nAdd one first to receive signals.",
                chat_id=chat_id,
                reply_markup=main_menu_keyboard(),
            )
            return
        await self._client.send_message(
            "Choose an account.", chat_id=chat_id, reply_markup=account_list_keyboard(accounts)
        )

    async def _show_account(
        self, db: AsyncSession, user: User, chat_id: str, account_id: int
    ) -> None:
        account = await get_account(db, user_id=user.id, account_id=account_id)
        if account is None:
            await self._client.send_message("Account not found.", chat_id=chat_id)
            return
        open_trades = len(await list_active_trades(db, account_id=account.id))
        history = await recent_balance_history(db, account.id, 3)
        suffix = ""
        if history:
            suffix = "\n\nRecent balance updates:\n" + "\n".join(
                f"{item.old_balance} → {item.new_balance}" for item in history
            )
        await self._client.send_message(
            format_account_detail(account, open_trades) + suffix,
            chat_id=chat_id,
            reply_markup=account_detail_keyboard(account.id),
        )

    async def _choose_signal_account(self, db: AsyncSession, user: User, chat_id: str) -> None:
        accounts = await list_user_accounts(db, user.id)
        active = [account for account in accounts if account.status == "active"]
        if not active:
            await self._client.send_message(
                "You do not have any saved accounts yet.",
                chat_id=chat_id,
                reply_markup=main_menu_keyboard(),
            )
            return
        await self._client.send_message(
            "Choose account for signal.",
            chat_id=chat_id,
            reply_markup=account_choice_keyboard(active, "user:signal:account"),
        )

    async def _choose_balance_account(self, db: AsyncSession, user: User, chat_id: str) -> None:
        accounts = await list_user_accounts(db, user.id)
        if not accounts:
            await self._client.send_message(
                "You do not have any saved accounts yet.",
                chat_id=chat_id,
                reply_markup=main_menu_keyboard(),
            )
            return
        await self._client.send_message(
            "Choose account to update.",
            chat_id=chat_id,
            reply_markup=account_choice_keyboard(accounts, "user:balance:update"),
        )

    async def _offer_signal(
        self, db: AsyncSession, user: User, chat_id: str, account_id: int
    ) -> None:
        account = await get_account(db, user_id=user.id, account_id=account_id)
        if account is None:
            await self._client.send_message("Account not found.", chat_id=chat_id)
            return
        try:
            signal = await get_signal_for_account(
                db, user=user, account=account, provider=self._signal_provider
            )
        except ValueError as exc:
            db.add(
                BotEvent(
                    event_type="signal.request.blocked",
                    severity="warning",
                    message=str(exc),
                    payload={"user_id": user.id, "account_id": account.id},
                )
            )
            await self._client.send_message(
                str(exc), chat_id=chat_id, reply_markup=main_menu_keyboard()
            )
            return
        if signal is None:
            db.add(
                BotEvent(
                    event_type="signal.request.unavailable",
                    severity="info",
                    message="No valid signal was available for account.",
                    payload={"user_id": user.id, "account_id": account.id},
                )
            )
            await self._client.send_message(
                "No valid signal is available right now for this account.\nPlease try again later.",
                chat_id=chat_id,
                reply_markup=main_menu_keyboard(),
            )
            return
        self._last_signal_offers[(user.id, account.id)] = signal.id
        db.add(
            BotEvent(
                event_type="signal.offered",
                severity="info",
                message=f"Signal {signal.id} offered to user {user.id}.",
                payload={
                    "user_id": user.id,
                    "account_id": account.id,
                    "signal_id": signal.id,
                    "symbol": signal.symbol,
                    "direction": signal.direction,
                },
            )
        )
        await self._client.send_message(
            await format_signal_offer(db, signal, account),
            chat_id=chat_id,
            reply_markup=signal_offer_keyboard(signal.id, account.id),
        )

    async def _follow_signal(
        self, db: AsyncSession, user: User, chat_id: str, signal_id: int, account_id: int
    ) -> None:
        account = await get_account(db, user_id=user.id, account_id=account_id)
        signal = await db.get(Signal, signal_id)
        if account is None or signal is None:
            await self._client.send_message("Signal or account not found.", chat_id=chat_id)
            return
        if self._last_signal_offers.get((user.id, account.id)) != signal.id:
            await self._client.send_message(
                "This signal offer is no longer active. Please request a new signal.",
                chat_id=chat_id,
                reply_markup=main_menu_keyboard(),
            )
            return
        if await list_active_trades(db, account_id=account.id):
            await self._client.send_message(
                "This account already has an active trade.",
                chat_id=chat_id,
                reply_markup=main_menu_keyboard(),
            )
            return
        trade = await create_trade_from_signal(db, user=user, account=account, signal=signal)
        await log_signal_delivery(db, user=user, account=account, signal=signal, status="followed")
        self._last_signal_offers.pop((user.id, account.id), None)
        db.add(
            BotEvent(
                event_type="trade.created",
                severity="info",
                message=f"Internal active trade {trade.id} created.",
                payload={
                    "user_id": user.id,
                    "account_id": account.id,
                    "signal_id": signal.id,
                    "trade_id": trade.id,
                    "symbol": trade.symbol,
                    "side": trade.side,
                },
            )
        )
        await self._client.send_message(
            "✅ Active trade created.\n\n" + format_trade_detail(trade),
            chat_id=chat_id,
            reply_markup=main_menu_keyboard(),
        )

    async def _show_trades(self, db: AsyncSession, user: User, chat_id: str) -> None:
        trades = await list_active_trades(db, user_id=user.id)
        if not trades:
            await self._client.send_message(
                "No active trades.", chat_id=chat_id, reply_markup=main_menu_keyboard()
            )
            return
        await self._client.send_message(
            "Active trades.", chat_id=chat_id, reply_markup=trade_list_keyboard(trades)
        )

    async def _get_user_for_action(self, db: AsyncSession, telegram_id: int) -> User | None:
        user, _ = await get_or_create_user_from_telegram(db, telegram_id=telegram_id)
        return user

    async def _handle_edit_account_input(
        self,
        db: AsyncSession,
        user: User,
        chat_id: str,
        telegram_id: int,
        session: UserSession,
        text: str,
    ) -> None:
        if session.target_account_id is None or session.step is None:
            raise ValueError("Missing account edit context.")
        account = await get_account(db, user_id=user.id, account_id=session.target_account_id)
        if account is None:
            raise ValueError("Account not found.")
        kwargs: dict[str, object] = {}
        if session.step == "name":
            kwargs["account_name"] = text.strip()
        elif session.step == "balance":
            kwargs["current_balance"] = parse_positive_decimal(text, "Balance")
        elif session.step == "leverage":
            kwargs["leverage"] = parse_positive_int(text, "Leverage")
        elif session.step == "max":
            kwargs["max_trade_amount_after_leverage"] = parse_positive_decimal(
                text, "Max trade amount"
            )
        else:
            raise ValueError("Unknown account field.")
        await update_account(db, account=account, **kwargs)
        self._sessions.clear(telegram_id)
        db.add(
            BotEvent(
                event_type="account.updated",
                severity="info",
                message=f"Account {account.id} updated by user {user.id}.",
                payload={"user_id": user.id, "account_id": account.id, "field": session.step},
            )
        )
        await self._client.send_message("✅ Account updated.", chat_id=chat_id)
        await self._show_account(db, user, chat_id, account.id)

    def _find_offered_account(self, user_id: int, signal_id: int) -> int | None:
        for (offered_user_id, account_id), offered_signal_id in self._last_signal_offers.items():
            if offered_user_id == user_id and offered_signal_id == signal_id:
                return account_id
        return None

    async def _notify_admins_new_user(self, user: User) -> None:
        text = (
            "<b>New access request</b>\n\n"
            f"User ID: {user.id}\n"
            f"Telegram ID: {user.telegram_id}\n"
            f"Username: {html_escape(user.telegram_username or 'n/a')}"
        )
        reply_markup = {"inline_keyboard": [[
            {"text": "Approve User", "callback_data": f"adm:u:ap:{user.id}"},
            {"text": "Reject User", "callback_data": f"adm:u:rj:{user.id}"},
        ], [{"text": "View Profile", "callback_data": f"adm:u:v:{user.id}"}]]}
        for admin_id in self._admin_ids_provider():
            await self._client.send_message(text, chat_id=str(admin_id), reply_markup=reply_markup)


def make_signal_provider(name: str, app_env: str) -> SignalProvider:
    if name == "mock" and app_env != "production":
        return MockSignalProvider()
    return ExistingSignalProvider()
