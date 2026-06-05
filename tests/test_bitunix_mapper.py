from decimal import Decimal

from app.bitunix.mapper import map_kline_payload, map_trading_pair, timeframe_to_channel


def test_bitunix_ws_kline_payload_maps_to_internal_candle() -> None:
    candle = map_kline_payload(
        "btcusdt",
        "market_kline_1min",
        {"o": "1", "h": "2", "l": "0.5", "c": "1.5", "b": "10", "q": "15", "ts": 1704067200000},
    )
    assert candle.symbol == "BTCUSDT"
    assert candle.timeframe == "1m"
    assert candle.close == Decimal("1.5")
    assert candle.quote_volume == Decimal("15")


def test_timeframe_mapping_includes_curated_set() -> None:
    assert timeframe_to_channel("1h") == "market_kline_60min"
    assert timeframe_to_channel("2h") == "market_kline_2h"
    assert timeframe_to_channel("1M") == "market_kline_1month"


def test_trading_pair_mapper() -> None:
    pair = map_trading_pair(
        {"symbol": "btcusdt", "baseAsset": "BTC", "quoteAsset": "USDT", "symbolStatus": "OPEN"}
    )
    assert pair is not None
    assert pair.symbol == "BTCUSDT"
    assert pair.symbol_status == "OPEN"
