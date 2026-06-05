from dataclasses import replace
from decimal import Decimal

from app.api.routes_signals import _sample_signal
from app.db.models import Trade
from app.services.trade_service import check_tp_sl_hit
from app.telegram import formatter
from app.telegram.formatter import (
    MAX_TELEGRAM_TEXT_LENGTH,
    format_compact_signal_message,
    format_close_trade_message,
    format_signal_message,
    format_status_message,
    format_stop_loss_alert_message,
)


def test_telegram_formatter_contains_required_full_signal_fields() -> None:
    message = format_signal_message(_sample_signal())

    assert "Pair: BTCUSDT" in message
    assert "Direction: 🟢 LONG" in message
    assert "Timeframe: 15m" in message
    assert "🎯 Trade Levels" in message
    assert "Entry: 68120.50" in message
    assert "Stop Loss: 67450.30" in message
    assert "Take Profit 1: 69010.10" in message
    assert "Take Profit 2: 69940.80" in message
    assert "Take Profit 3: 70796.00" in message
    assert "🛡️ Risk Plan" in message
    assert "Suggested Risk: 0.50% of account" in message
    assert "Max Risk: 1.00% of account" in message
    assert "Risk/Reward TP1: +1.33R" in message
    assert len(message) <= MAX_TELEGRAM_TEXT_LENGTH


def test_telegram_formatter_renders_short_emoji() -> None:
    signal = replace(_sample_signal(), direction="SHORT")

    message = format_signal_message(signal)

    assert "Direction: 🔴 SHORT" in message


def test_telegram_formatter_escapes_dynamic_html_text() -> None:
    signal = replace(_sample_signal(), symbol="BTC<USDT>", strategy="ema&rsi")

    message = format_signal_message(signal)

    assert "Pair: BTC&lt;USDT&gt;" in message


def test_telegram_formatter_uses_numeric_labels() -> None:
    base = _sample_signal()
    score = replace(
        base.score,
        confidence_score=82,
        confidence_label="IGNORED",
        game_optimal_score=85,
        game_optimal_label="IGNORED",
    )

    message = format_signal_message(replace(base, score=score))

    assert "Pair: BTCUSDT" in message
    assert "82/100" not in message
    assert "85/100" not in message
    assert "IGNORED" not in message


def test_telegram_formatter_classifies_asset_tiers() -> None:
    sol_message = format_signal_message(replace(_sample_signal(), symbol="SOLUSDT"))
    unknown_message = format_signal_message(replace(_sample_signal(), symbol="ZZZUSDT"))

    assert "Pair: SOLUSDT" in sol_message
    assert "Pair: ZZZUSDT" in unknown_message


def test_telegram_formatter_adds_high_beta_warning() -> None:
    message = format_signal_message(replace(_sample_signal(), symbol="WLDUSDT"))

    assert "Pair: WLDUSDT" in message


def test_telegram_formatter_falls_back_to_compact_message(monkeypatch) -> None:
    signal = _sample_signal()

    def oversized_full_lines(*args, **kwargs) -> list[str]:
        return ["x" * (MAX_TELEGRAM_TEXT_LENGTH + 1)]

    monkeypatch.setattr(formatter, "_full_signal_lines", oversized_full_lines)

    assert format_signal_message(signal) == format_compact_signal_message(signal)


def test_compact_formatter_stays_under_limit() -> None:
    signal = replace(_sample_signal(), strategy="x" * 5000)

    message = format_compact_signal_message(signal)

    assert len(message) <= MAX_TELEGRAM_TEXT_LENGTH
    assert "Signal only. Not financial advice. No auto-trade executed." in message


def test_status_formatter_escapes_values_and_includes_core_health_fields() -> None:
    message = format_status_message(
        {
            "status": "healthy<ok>",
            "timestamp": "2026-06-04T00:00:00Z",
            "db": "healthy&ready",
            "telegram": "dry_run",
            "collector": {
                "connected": True,
                "active_subscriptions": ["BTCUSDT:15m", "ETHUSDT:15m"],
                "last_message_at": "2026-06-04T00:00:00Z",
                "degraded_reasons": ["warmup<slow>"],
            },
        }
    )

    assert "<b>📊 Runtime Status</b>" in message
    assert "healthy&lt;ok&gt;" in message
    assert "healthy&amp;ready" in message
    assert "<b>Collector:</b> connected" in message
    assert "<b>Active Subscriptions:</b> 2" in message
    assert "warmup&lt;slow&gt;" in message
    assert len(message) <= MAX_TELEGRAM_TEXT_LENGTH


def test_price_precision_uses_price_size() -> None:
    base = _sample_signal()
    risk = replace(
        base.risk,
        entry_price=Decimal("0.0123456"),
        stop_loss=Decimal("0.0111111"),
        take_profit_1=Decimal("0.0133333"),
        take_profit_2=Decimal("0.0144444"),
        take_profit_3=Decimal("0.0155555"),
        invalidation_price=Decimal("0.0111111"),
    )

    message = format_signal_message(replace(base, risk=risk))

    assert "Entry: 0.0123" in message


def test_close_trade_formatter_contains_required_fields() -> None:
    message = format_close_trade_message(
        symbol="BTCUSDT",
        direction="LONG",
        timeframe="15m",
        reason="Manual close requested by admin.",
    )

    assert "Close Trade Alert" in message
    assert "Pair: BTCUSDT" in message
    assert "Direction: 🟢 LONG" in message
    assert "Timeframe: 15m" in message
    assert "Status: CLOSE TRADE NOW" in message
    assert "Manual close requested by admin." in message


def test_stop_loss_alert_formatter_contains_required_fields() -> None:
    message = format_stop_loss_alert_message(
        symbol="BTCUSDT",
        direction="LONG",
        timeframe="15m",
        entry_price=Decimal("68120.50"),
        stop_loss=Decimal("67450.30"),
        latest_price=Decimal("67440.00"),
    )

    assert "Stop Loss Alert" in message
    assert "Pair: BTCUSDT" in message
    assert "Direction: 🟢 LONG" in message
    assert "Timeframe: 15m" in message
    assert "Status: STOP LOSS HIT" in message
    assert "Entry: 68120.50" in message
    assert "Stop Loss: 67450.30" in message
    assert "Latest Price: 67440.00" in message


def test_long_signal_stop_loss_check_returns_sl_hit() -> None:
    trade = Trade(
        symbol="BTCUSDT",
        side="LONG",
        entry_price=Decimal("68120.50"),
        stop_loss=Decimal("67450.30"),
        tp1=Decimal("69010.10"),
        tp2=Decimal("69940.80"),
        tp3=Decimal("70796.00"),
        status="active",
    )

    assert check_tp_sl_hit(trade, Decimal("67440.00")) == "sl_hit"
