import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.telegram.admin.handlers import AdminBotController
from app.telegram.client import TelegramClient
from app.telegram.user_handlers import UserBotController, make_signal_provider

logger = logging.getLogger(__name__)
StatusProvider = Callable[[], Awaitable[str]]

ADMIN_COMMANDS = {
    "/admin",
    "/users",
    "/add_user",
    "/pending_users",
    "/find_user",
    "/settings",
    "/help_admin",
}


class TelegramCommandListener:
    def __init__(
        self,
        token: str,
        admin_user_ids: set[int],
        client: TelegramClient,
        status_provider: StatusProvider,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
        admin_session_ttl_minutes: int = 15,
        signal_provider_name: str = "existing",
        app_env: str = "production",
    ) -> None:
        self._token = token
        self._admin_user_ids = admin_user_ids
        self._client = client
        self._status_provider = status_provider
        self._http = httpx.AsyncClient(timeout=35)
        self._offset = 0
        self._running = False
        self._admin_controller = (
            AdminBotController(
                client=client,
                session_factory=session_factory,
                env_admin_ids=admin_user_ids,
                status_provider=status_provider,
                session_ttl_minutes=admin_session_ttl_minutes,
            )
            if session_factory is not None
            else None
        )
        self._user_controller = (
            UserBotController(
                client=client,
                session_factory=session_factory,
                admin_ids_provider=lambda: self._admin_user_ids,
                signal_provider=make_signal_provider(signal_provider_name, app_env),
            )
            if session_factory is not None
            else None
        )

    async def close(self) -> None:
        self._running = False
        await self._http.aclose()

    async def run(self) -> None:
        if not self._admin_user_ids:
            logger.info("telegram admin commands disabled because no admin ids are configured")
        if self._admin_controller is None and self._user_controller is None:
            return
        self._running = True
        while self._running:
            try:
                await self._poll_once()
            except Exception:
                logger.exception("telegram command polling failed")
                await asyncio.sleep(5)

    async def _poll_once(self) -> None:
        response = await self._http.get(
            f"https://api.telegram.org/bot{self._token}/getUpdates",
            params={
                "offset": self._offset,
                "timeout": 20,
                "allowed_updates": '["message","callback_query"]',
            },
        )
        response.raise_for_status()
        body: dict[str, Any] = response.json()
        for update in body.get("result", []):
            self._offset = max(self._offset, int(update["update_id"]) + 1)
            callback_query = update.get("callback_query")
            if callback_query:
                data = str(callback_query.get("data") or "")
                if data.startswith("adm:") and self._admin_controller:
                    await self._admin_controller.handle_callback(callback_query)
                elif data.startswith("user:") and self._user_controller:
                    await self._user_controller.handle_callback(callback_query)
                else:
                    await self._client.answer_callback_query(
                        str(callback_query.get("id") or ""), "Unknown action."
                    )
                continue
            message = update.get("message") or {}
            await self._route_message(message)

    async def _route_message(self, message: dict[str, Any]) -> None:
        user_id = int((message.get("from") or {}).get("id") or 0)
        text = str(message.get("text") or "")
        if not text.strip():
            return
        command = text.split()[0].lower()
        if command == "/admin" and self._admin_controller:
            await self._admin_controller.handle_message(message)
        elif (
            user_id in self._admin_user_ids
            and self._admin_controller
            and (
                command in ADMIN_COMMANDS
                or command == "/start"
                or self._admin_controller.has_session(user_id)
            )
        ):
            await self._admin_controller.handle_message(message)
        elif self._user_controller:
            await self._user_controller.handle_message(message)
        else:
            await self._handle(text, str((message.get("chat") or {}).get("id") or user_id))

    async def _handle(self, text: str, chat_id: str | None = None) -> None:
        command = text.split()[0].lower()
        if command in {"/start", "/help"}:
            await self._client.send_message(
                "Use /start to open the bot. Admins can use /admin.",
                chat_id=chat_id,
            )
        elif command == "/status":
            await self._client.send_message(await self._status_provider(), chat_id=chat_id)
        elif command in {"/symbols", "/lastsignals", "/risk", "/scores"}:
            await self._client.send_message(
                f"{command} details are available through the admin API.", chat_id=chat_id
            )
        elif command in {"/pause", "/resume"}:
            await self._client.send_message(
                "Runtime pause/resume is available through the admin API.", chat_id=chat_id
            )
