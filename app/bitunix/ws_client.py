import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

import websockets
from websockets.client import WebSocketClientProtocol

from app.bitunix.mapper import normalize_ws_payload, timeframe_to_channel
from app.bitunix.schemas import BitunixMessage

logger = logging.getLogger(__name__)
MessageHandler = Callable[[BitunixMessage], Awaitable[None]]


class BitunixWebSocketClient:
    max_subscriptions = 200

    def __init__(
        self, url: str, symbols: list[str], timeframes: list[str], handler: MessageHandler
    ) -> None:
        self._url = url
        self._symbols = [symbol.upper() for symbol in symbols]
        self._timeframes = timeframes
        self._handler = handler
        self._running = False
        self.active_subscriptions: list[str] = []

    async def stop(self) -> None:
        self._running = False

    async def run_forever(self) -> None:
        self._running = True
        backoff = 1
        while self._running:
            try:
                async with websockets.connect(self._url, ping_interval=None) as ws:
                    await self._subscribe(ws)
                    backoff = 1
                    await asyncio.gather(self._receive_loop(ws), self._keepalive(ws))
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("bitunix websocket disconnected")
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 60)

    async def _subscribe(self, ws: WebSocketClientProtocol) -> None:
        args = []
        self.active_subscriptions = []
        for symbol in self._symbols:
            for timeframe in self._timeframes:
                channel = timeframe_to_channel(timeframe)
                args.append({"symbol": symbol, "ch": channel})
                self.active_subscriptions.append(f"{symbol}:{channel}")
        if len(args) > self.max_subscriptions:
            raise ValueError(
                f"subscription count {len(args)} exceeds safety limit {self.max_subscriptions}"
            )
        await ws.send(json.dumps({"op": "subscribe", "args": args}))

    async def unsubscribe_all(self, ws: WebSocketClientProtocol) -> None:
        args = []
        for subscription in self.active_subscriptions:
            symbol, channel = subscription.split(":", 1)
            args.append({"symbol": symbol, "ch": channel})
        if args:
            await ws.send(json.dumps({"op": "unsubscribe", "args": args}))

    async def _keepalive(self, ws: WebSocketClientProtocol) -> None:
        while self._running:
            await asyncio.sleep(20)
            try:
                await ws.send(json.dumps({"op": "ping", "ping": int(time.time())}))
            except Exception:
                return

    async def _receive_loop(self, ws: WebSocketClientProtocol) -> None:
        async for raw in ws:
            message: dict[str, Any] = json.loads(raw)
            op = message.get("op")
            if op == "ping":
                await ws.send(json.dumps({"op": "pong"}))
                continue
            if op == "pong" or message.get("event"):
                continue
            channel, symbol, data = normalize_ws_payload(message)
            if channel and symbol and data:
                await self._handler(BitunixMessage(channel=channel, symbol=symbol, data=data))
