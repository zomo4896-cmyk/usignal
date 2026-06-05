from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class CandleData:
    symbol: str
    timeframe: str
    open_time: datetime
    close_time: datetime | None
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    base_volume: Decimal | None
    quote_volume: Decimal | None
    source: str = "bitunix"
    is_closed: bool = False


@dataclass(frozen=True)
class TickerData:
    symbol: str
    last_price: Decimal | None
    event_time: datetime | None
    mark_price: Decimal | None = None
    high_24h: Decimal | None = None
    low_24h: Decimal | None = None
    base_volume_24h: Decimal | None = None
    quote_volume_24h: Decimal | None = None
    change_24h: Decimal | None = None


@dataclass(frozen=True)
class BitunixMessage:
    channel: str
    symbol: str
    data: dict[str, Any]


@dataclass(frozen=True)
class TradingPair:
    symbol: str
    base_asset: str
    quote_asset: str
    symbol_status: str | None = None
