from datetime import timedelta
from decimal import Decimal
from typing import Any

from app.bitunix.schemas import CandleData, TickerData, TradingPair
from app.utils.time import from_millis, utc_now

TIMEFRAME_TO_CHANNEL = {
    "1m": "market_kline_1min",
    "3m": "market_kline_3min",
    "5m": "market_kline_5min",
    "15m": "market_kline_15min",
    "30m": "market_kline_30min",
    "1h": "market_kline_60min",
    "2h": "market_kline_2h",
    "4h": "market_kline_4h",
    "6h": "market_kline_6h",
    "8h": "market_kline_8h",
    "12h": "market_kline_12h",
    "1d": "market_kline_1day",
    "3d": "market_kline_3day",
    "1w": "market_kline_1week",
    "1M": "market_kline_1month",
}
CHANNEL_TO_TIMEFRAME = {value: key for key, value in TIMEFRAME_TO_CHANNEL.items()}
TIMEFRAME_SECONDS = {
    "1m": 60,
    "3m": 180,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "2h": 7200,
    "4h": 14400,
    "6h": 21600,
    "8h": 28800,
    "12h": 43200,
    "1d": 86400,
    "3d": 259200,
    "1w": 604800,
    "1M": 2592000,
}


def timeframe_to_channel(timeframe: str) -> str:
    return TIMEFRAME_TO_CHANNEL[timeframe]


def decimal_from(value: Any, default: str | None = "0") -> Decimal | None:
    if value is None or value == "":
        return Decimal(default) if default is not None else None
    return Decimal(str(value))


def normalize_ws_payload(message: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    channel = str(message.get("ch") or "")
    symbol = str(message.get("symbol") or "").upper()
    arg = message.get("arg") or {}
    channel = channel or str(arg.get("ch") or "")
    symbol = symbol or str(arg.get("symbol") or "").upper()
    data = message.get("data")
    if isinstance(data, list):
        data = data[0] if data else {}
    if not isinstance(data, dict):
        data = {}
    if "ts" not in data and message.get("ts") is not None:
        data["ts"] = message["ts"]
    return channel, symbol, data


def map_kline_payload(symbol: str, channel: str, payload: dict[str, Any]) -> CandleData:
    timeframe = CHANNEL_TO_TIMEFRAME[channel]
    open_time = from_millis(payload.get("ts") or payload.get("t") or payload.get("time"))
    return CandleData(
        symbol=symbol.upper(),
        timeframe=timeframe,
        open_time=open_time,
        close_time=open_time + timedelta(seconds=TIMEFRAME_SECONDS[timeframe]),
        open=decimal_from(payload.get("o"), "0") or Decimal("0"),
        high=decimal_from(payload.get("h"), "0") or Decimal("0"),
        low=decimal_from(payload.get("l"), "0") or Decimal("0"),
        close=decimal_from(payload.get("c"), "0") or Decimal("0"),
        base_volume=decimal_from(payload.get("b") or payload.get("baseVol"), None),
        quote_volume=decimal_from(payload.get("q") or payload.get("quoteVol"), None),
        is_closed=bool(payload.get("is_closed") or payload.get("confirm") or payload.get("closed")),
    )


def map_rest_kline(symbol: str, timeframe: str, payload: dict[str, Any]) -> CandleData:
    open_time = from_millis(payload.get("ts") or payload.get("time") or payload.get("openTime"))
    return CandleData(
        symbol=symbol.upper(),
        timeframe=timeframe,
        open_time=open_time,
        close_time=open_time + timedelta(seconds=TIMEFRAME_SECONDS[timeframe]),
        open=decimal_from(payload.get("o") or payload.get("open"), "0") or Decimal("0"),
        high=decimal_from(payload.get("h") or payload.get("high"), "0") or Decimal("0"),
        low=decimal_from(payload.get("l") or payload.get("low"), "0") or Decimal("0"),
        close=decimal_from(payload.get("c") or payload.get("close"), "0") or Decimal("0"),
        base_volume=decimal_from(payload.get("b") or payload.get("baseVol"), None),
        quote_volume=decimal_from(payload.get("q") or payload.get("quoteVol"), None),
        is_closed=True,
    )


def map_ticker_payload(symbol: str, payload: dict[str, Any]) -> TickerData:
    return TickerData(
        symbol=symbol.upper(),
        last_price=decimal_from(
            payload.get("la") or payload.get("last") or payload.get("lastPrice"), None
        ),
        mark_price=decimal_from(payload.get("mp") or payload.get("markPrice"), None),
        high_24h=decimal_from(payload.get("h") or payload.get("high24h"), None),
        low_24h=decimal_from(payload.get("l") or payload.get("low24h"), None),
        base_volume_24h=decimal_from(payload.get("b") or payload.get("baseVol"), None),
        quote_volume_24h=decimal_from(payload.get("q") or payload.get("quoteVol"), None),
        change_24h=decimal_from(payload.get("r") or payload.get("change24h"), None),
        event_time=from_millis(payload["ts"]) if payload.get("ts") else utc_now(),
    )


def map_trading_pair(payload: dict[str, Any]) -> TradingPair | None:
    symbol = str(payload.get("symbol") or payload.get("pair") or "").upper()
    if not symbol:
        return None
    quote = str(payload.get("quote") or payload.get("quoteAsset") or "USDT").upper()
    base = str(
        payload.get("base") or payload.get("baseAsset") or symbol.removesuffix(quote)
    ).upper()
    status = payload.get("symbolStatus") or payload.get("status")
    return TradingPair(
        symbol=symbol,
        base_asset=base,
        quote_asset=quote,
        symbol_status=str(status) if status else None,
    )
