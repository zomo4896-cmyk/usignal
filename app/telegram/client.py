import asyncio
import json
import logging
from typing import Any

import httpx

from app.utils.rate_limit import AsyncRateLimiter

logger = logging.getLogger(__name__)


class TelegramClient:
    def __init__(self, token: str, chat_id: str, dry_run: bool = False) -> None:
        self._token = token
        self._chat_id = chat_id
        self._chat_ids = _parse_chat_ids(chat_id)
        self._dry_run = dry_run
        self._client = httpx.AsyncClient(timeout=15)
        self._rate_limiter = AsyncRateLimiter(1.0)

    async def close(self) -> None:
        await self._client.aclose()

    async def send_message(
        self,
        text: str,
        *,
        chat_id: str | None = None,
        reply_markup: dict[str, object] | None = None,
    ) -> int | None:
        if len(text) > 4096:
            raise ValueError("Telegram message exceeds 4096 characters")
        if self._dry_run:
            logger.info("telegram dry-run message", extra={"text": text, "chat_id": chat_id})
            return None
        if chat_id is None and not self._chat_ids:
            logger.warning("telegram default chat is not configured; skipping broadcast")
            return None
        if chat_id is None and len(self._chat_ids) > 1:
            return await self._send_to_default_chats(text, reply_markup=reply_markup)
        return await self._rate_limiter.run(
            lambda: self._send_with_retries(text, chat_id=chat_id, reply_markup=reply_markup)
        )

    async def edit_message_text(
        self,
        text: str,
        *,
        chat_id: str,
        message_id: int,
        reply_markup: dict[str, object] | None = None,
    ) -> None:
        if len(text) > 4096:
            raise ValueError("Telegram message exceeds 4096 characters")
        if self._dry_run:
            logger.info("telegram dry-run edit", extra={"text": text, "chat_id": chat_id})
            return
        url = f"https://api.telegram.org/bot{self._token}/editMessageText"
        payload: dict[str, object] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        response = await self._client.post(url, json=payload)
        response.raise_for_status()

    async def answer_callback_query(self, callback_query_id: str, text: str | None = None) -> None:
        if self._dry_run:
            return
        payload: dict[str, object] = {"callback_query_id": callback_query_id}
        if text:
            payload["text"] = text
        response = await self._client.post(
            f"https://api.telegram.org/bot{self._token}/answerCallbackQuery",
            json=payload,
        )
        response.raise_for_status()

    async def _send_with_retries(
        self,
        text: str,
        *,
        chat_id: str | None = None,
        reply_markup: dict[str, object] | None = None,
    ) -> int | None:
        url = f"https://api.telegram.org/bot{self._token}/sendMessage"
        payload: dict[str, object] = {
            "chat_id": chat_id or self._chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        for attempt in range(1, 4):
            try:
                response = await self._client.post(url, json=payload)
                response.raise_for_status()
                body: dict[str, Any] = response.json()
                if not body.get("ok"):
                    raise RuntimeError(f"Telegram returned not ok: {body}")
                result = body.get("result") or {}
                return int(result["message_id"]) if "message_id" in result else None
            except Exception:
                if attempt == 3:
                    raise
                await asyncio.sleep(attempt)
        return None

    async def _send_to_default_chats(
        self,
        text: str,
        *,
        reply_markup: dict[str, object] | None = None,
    ) -> int | None:
        first_message_id: int | None = None
        last_error: Exception | None = None
        for chat_id in self._chat_ids:
            try:
                message_id = await self._rate_limiter.run(
                    lambda chat_id=chat_id: self._send_with_retries(
                        text, chat_id=chat_id, reply_markup=reply_markup
                    )
                )
                if first_message_id is None:
                    first_message_id = message_id
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "telegram send failed for default chat",
                    extra={"chat_id": chat_id},
                    exc_info=exc,
                )
        if first_message_id is not None:
            return first_message_id
        if last_error is not None:
            raise last_error
        return None


def _parse_chat_ids(value: str) -> list[str]:
    raw = value.strip()
    if raw in {"", "0"}:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        parsed = None
    if isinstance(parsed, list):
        return [str(item).strip() for item in parsed if str(item).strip() not in {"", "0"}]
    return [part.strip() for part in raw.split(",") if part.strip() not in {"", "0"}]
