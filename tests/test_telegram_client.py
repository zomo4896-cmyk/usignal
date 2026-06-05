import pytest

from app.telegram.client import TelegramClient, _parse_chat_ids


def test_parse_chat_ids_supports_csv_and_json_arrays() -> None:
    assert _parse_chat_ids("111,222") == ["111", "222"]
    assert _parse_chat_ids("[111, 222]") == ["111", "222"]
    assert _parse_chat_ids("0") == []


async def test_default_send_broadcasts_to_all_configured_chats(monkeypatch) -> None:
    client = TelegramClient("token", "111,222")
    sent: list[str | None] = []

    async def fake_send(text: str, *, chat_id: str | None = None, reply_markup=None) -> int:
        sent.append(chat_id)
        return int(chat_id or "0")

    monkeypatch.setattr(client, "_send_with_retries", fake_send)
    try:
        message_id = await client.send_message("hello")
    finally:
        await client.close()

    assert message_id == 111
    assert sent == ["111", "222"]


async def test_default_send_continues_after_one_chat_failure(monkeypatch) -> None:
    client = TelegramClient("token", "111,222")
    sent: list[str | None] = []

    async def fake_send(text: str, *, chat_id: str | None = None, reply_markup=None) -> int:
        sent.append(chat_id)
        if chat_id == "111":
            raise RuntimeError("blocked")
        return 222

    monkeypatch.setattr(client, "_send_with_retries", fake_send)
    try:
        message_id = await client.send_message("hello")
    finally:
        await client.close()

    assert message_id == 222
    assert sent == ["111", "222"]


async def test_default_send_raises_when_all_default_chats_fail(monkeypatch) -> None:
    client = TelegramClient("token", "111,222")

    async def fake_send(text: str, *, chat_id: str | None = None, reply_markup=None) -> int:
        raise RuntimeError(f"blocked {chat_id}")

    monkeypatch.setattr(client, "_send_with_retries", fake_send)
    try:
        with pytest.raises(RuntimeError, match="blocked 222"):
            await client.send_message("hello")
    finally:
        await client.close()
