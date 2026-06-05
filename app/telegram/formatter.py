from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app.signals.models import SignalCandidate
from app.utils.html import html_escape

MAX_TELEGRAM_TEXT_LENGTH = 4096
DISCLAIMER = "Signal only. Not financial advice. No automatic trade executed. Manage risk manually."
COMPACT_DISCLAIMER = "Signal only. Not financial advice. No auto-trade executed."
SECTION_SEPARATOR = "━━━━━━━━━━━━━━━━━━"

CORE_MAJOR_SYMBOLS = {"BTC", "ETH"}
LARGE_CAP_SYMBOLS = {
    "SOL",
    "XRP",
    "BNB",
    "DOGE",
    "ADA",
    "LINK",
    "AVAX",
    "DOT",
    "TRX",
    "XLM",
    "LTC",
}
HIGH_BETA_SYMBOLS = {
    "SUI",
    "INJ",
    "OP",
    "ARB",
    "WLD",
    "APT",
    "NEAR",
    "FIL",
    "ATOM",
    "RUNE",
    "JUP",
    "LDO",
    "CRV",
    "DYDX",
    "UNI",
    "AAVE",
    "HBAR",
    "ONDO",
    "JTO",
    "POL",
}
MEME_NARRATIVE_SYMBOLS = {
    "TRUMP",
    "MELANIA",
    "PENGU",
    "DOGS",
    "WIF",
    "1000SHIB",
    "TURBO",
    "PEOPLE",
    "ACT",
    "COOKIE",
    "BAN",
}
AI_NARRATIVE_SYMBOLS = {"AIXBT", "VVV", "GRASS"}
COMMODITY_HEDGE_SYMBOLS = {"PAXG"}
PRIVACY_SPECIAL_SYMBOLS = {"XMR"}


def format_signal_message(signal: SignalCandidate) -> str:
    message = _join(_full_signal_lines(signal, include_game_optimal=True, include_indicators=True))
    if len(message) <= MAX_TELEGRAM_TEXT_LENGTH:
        return message

    shorter_message = _join(
        _full_signal_lines(signal, include_game_optimal=True, include_indicators=False)
    )
    if len(shorter_message) <= MAX_TELEGRAM_TEXT_LENGTH:
        return shorter_message

    shortest_full = _join(
        _full_signal_lines(signal, include_game_optimal=False, include_indicators=False)
    )
    if len(shortest_full) <= MAX_TELEGRAM_TEXT_LENGTH:
        return shortest_full

    return format_compact_signal_message(signal)


def format_compact_signal_message(signal: SignalCandidate) -> str:
    direction = _direction(signal)
    direction_emoji = _direction_emoji(direction)
    lines = [
        f"<b>🚨 Signal: {_code(signal.symbol)}</b>",
        "",
        f"{direction_emoji} <b>{html_escape(direction)}</b> | {_code(signal.timeframe)} | "
        f"{html_escape(signal.strategy)}",
        "",
        "<b>Confidence:</b> "
        f"{signal.score.confidence_score}/100 "
        f"{html_escape(_confidence_label(signal.score.confidence_score))}",
        "<b>GOSS:</b> "
        f"{signal.score.game_optimal_score}/100 "
        f"{html_escape(_game_optimal_label(signal.score.game_optimal_score))}",
        f"<b>EV:</b> {_format_r(signal.score.expected_value_r)}",
        f"<b>Win Prob:</b> {_format_probability(signal.score.estimated_win_probability)}",
        f"<b>Model:</b> {html_escape(_model_version(signal))}",
        "",
        f"<b>Entry:</b> {_code(_format_price(signal.risk.entry_price))}",
        f"<b>SL:</b> {_code(_format_price(signal.risk.stop_loss))}",
        f"<b>TP1:</b> {_code(_format_price(signal.risk.take_profit_1))}",
        f"<b>TP2:</b> {_code(_format_price(signal.risk.take_profit_2))}",
        f"<b>TP3:</b> {_code(_format_price(signal.risk.take_profit_3))}",
        "",
        "<b>Risk:</b> "
        f"{_format_percent(signal.risk.suggested_risk_pct)} suggested / "
        f"{_format_percent(signal.risk.max_risk_pct)} max",
        "<b>R:R:</b> "
        f"TP1 {_format_r(signal.risk.risk_reward_1)} | "
        f"TP2 {_format_r(signal.risk.risk_reward_2)} | "
        f"TP3 {_format_r(signal.risk.risk_reward_3)}",
        "",
        f"<b>Regime:</b> {html_escape(_market_regime(signal))}",
        f"<b>Liquidity:</b> {_format_score(signal.score.liquidity_score)}/100",
        "",
        f"<i>{COMPACT_DISCLAIMER}</i>",
    ]
    message = _join(lines)
    if len(message) <= MAX_TELEGRAM_TEXT_LENGTH:
        return message
    return _hard_trim_preserving_disclaimer(message, COMPACT_DISCLAIMER)


def format_test_signal_message() -> str:
    from app.api.routes_signals import _sample_signal

    return format_signal_message(_sample_signal())


def format_close_trade_message(
    *,
    symbol: str,
    direction: str,
    timeframe: str,
    reason: str = "Manual close requested by admin.",
    exit_price: Decimal | None = None,
    result: str | None = None,
) -> str:
    direction_label = direction.upper()
    lines = [
        "<b>🚨 Close Trade Alert</b>",
        "",
        f"Pair: {html_escape(symbol)}",
        f"Direction: {_direction_emoji(direction_label)} {html_escape(direction_label)}",
        f"Timeframe: {html_escape(timeframe)}",
        "",
        SECTION_SEPARATOR,
        "📌 Close Details",
        "",
        "Status: CLOSE TRADE NOW",
        f"Reason: {html_escape(reason)}",
    ]
    if exit_price is not None:
        lines.append(f"Exit Price: {_format_price(exit_price)}")
    if result:
        lines.append(f"Result: {html_escape(result)}")
    return _limit_text(_join(lines))


def format_stop_loss_alert_message(
    *,
    symbol: str,
    direction: str,
    timeframe: str,
    entry_price: Decimal,
    stop_loss: Decimal,
    latest_price: Decimal,
) -> str:
    direction_label = direction.upper()
    lines = [
        "<b>🛑 Stop Loss Alert</b>",
        "",
        f"Pair: {html_escape(symbol)}",
        f"Direction: {_direction_emoji(direction_label)} {html_escape(direction_label)}",
        f"Timeframe: {html_escape(timeframe)}",
        "",
        SECTION_SEPARATOR,
        "📌 Stop Loss Details",
        "",
        "Status: STOP LOSS HIT",
        f"Entry: {_format_price(entry_price)}",
        f"Stop Loss: {_format_price(stop_loss)}",
        f"Latest Price: {_format_price(latest_price)}",
        "",
        "Action: Close the trade and update account balance.",
    ]
    return _limit_text(_join(lines))


def format_status_message(status: dict[str, object]) -> str:
    collector = status.get("collector") if isinstance(status.get("collector"), dict) else {}
    collector_status = "connected" if collector.get("connected") else "disconnected"
    subscriptions = collector.get("active_subscriptions") or []
    degraded_reasons = collector.get("degraded_reasons") or []
    subscription_count = len(subscriptions) if isinstance(subscriptions, list) else 0
    reason_text = ", ".join(str(reason) for reason in degraded_reasons) or "none"

    return _limit_text(
        _join(
            [
                "<b>📊 Runtime Status</b>",
                "",
                f"<b>Status:</b> {html_escape(status.get('status', 'unknown'))}",
                f"<b>DB:</b> {html_escape(status.get('db', 'unknown'))}",
                f"<b>Telegram:</b> {html_escape(status.get('telegram', 'unknown'))}",
                f"<b>Collector:</b> {html_escape(collector_status)}",
                f"<b>Active Subscriptions:</b> {subscription_count}",
                f"<b>Last WS Message:</b> {html_escape(collector.get('last_message_at') or 'n/a')}",
                f"<b>Checked:</b> {html_escape(status.get('timestamp', 'n/a'))}",
                "",
                f"<b>Degraded Reasons:</b> {html_escape(reason_text)}",
            ]
        )
    )


def fmt_decimal(value: Decimal) -> str:
    return _format_price(value)


def _full_signal_lines(
    signal: SignalCandidate,
    *,
    include_game_optimal: bool,
    include_indicators: bool,
) -> list[str]:
    direction = _direction(signal)
    direction_emoji = _direction_emoji(direction)
    return [
        "<b>🚨 Trading Signal Alert</b>",
        "",
        f"Pair: {html_escape(signal.symbol)}",
        f"Direction: {direction_emoji} {html_escape(direction)}",
        f"Timeframe: {html_escape(signal.timeframe)}",
        "",
        SECTION_SEPARATOR,
        "🎯 Trade Levels",
        "",
        f"Entry: {_format_price(signal.risk.entry_price)}",
        f"Stop Loss: {_format_price(signal.risk.stop_loss)}",
        f"Take Profit 1: {_format_price(signal.risk.take_profit_1)}",
        f"Take Profit 2: {_format_price(signal.risk.take_profit_2)}",
        f"Take Profit 3: {_format_price(signal.risk.take_profit_3)}",
        "",
        SECTION_SEPARATOR,
        "🛡️ Risk Plan",
        "",
        f"Suggested Risk: {_format_percent(signal.risk.suggested_risk_pct)} of account",
        f"Max Risk: {_format_percent(signal.risk.max_risk_pct)} of account",
        f"Risk/Reward TP1: {_format_r(signal.risk.risk_reward_1)}",
        f"Risk/Reward TP2: {_format_r(signal.risk.risk_reward_2)}",
        f"Risk/Reward TP3: {_format_r(signal.risk.risk_reward_3)}",
    ]


def _asset_risk_tier(symbol: str) -> str:
    base = _base_symbol(symbol)
    if base in CORE_MAJOR_SYMBOLS:
        return "Core Major"
    if base in LARGE_CAP_SYMBOLS:
        return "Large Cap"
    if base in HIGH_BETA_SYMBOLS:
        return "High Beta"
    if base in MEME_NARRATIVE_SYMBOLS:
        return "Meme / Narrative"
    if base in AI_NARRATIVE_SYMBOLS:
        return "AI / Narrative"
    if base in COMMODITY_HEDGE_SYMBOLS:
        return "Commodity / Hedge"
    if base in PRIVACY_SPECIAL_SYMBOLS:
        return "Privacy / Special"
    return "Other"


def _base_symbol(symbol: str) -> str:
    normalized = symbol.upper().replace("-", "").replace("_", "")
    for suffix in ("USDT", "USDC", "USD", "PERP"):
        if normalized.endswith(suffix):
            return normalized[: -len(suffix)]
    return normalized


def _confidence_label(score: int) -> str:
    if score <= 39:
        return "LOW"
    if score <= 59:
        return "MEDIUM"
    if score <= 79:
        return "HIGH"
    return "VERY_HIGH"


def _game_optimal_label(score: int) -> str:
    if score <= 39:
        return "AVOID"
    if score <= 59:
        return "WEAK"
    if score <= 74:
        return "VALID"
    if score <= 84:
        return "STRONG"
    return "EXCELLENT"


def _direction(signal: SignalCandidate) -> str:
    return signal.direction.upper()


def _direction_emoji(direction: str) -> str:
    return "🟢" if direction == "LONG" else "🔴"


def _invalidation_text(signal: SignalCandidate) -> str:
    price = _code(_format_price(signal.risk.invalidation_price))
    if _direction(signal) == "LONG":
        return f"Bullish setup invalid below {price}"
    return f"Bearish setup invalid above {price}"


def _market_regime(signal: SignalCandidate) -> str:
    score = signal.score.regime_score
    direction = _direction(signal)
    if score >= Decimal("70"):
        return "TRENDING_UP" if direction == "LONG" else "TRENDING_DOWN"
    if score >= Decimal("50"):
        return "MIXED"
    return "CHOPPY"


def _model_version(signal: SignalCandidate) -> str:
    value = signal.payload().get("model_version")
    return str(value or "rule_goss_v1")


def _risk_warning_line(signal: SignalCandidate) -> str:
    tier = _asset_risk_tier(signal.symbol)
    liquidity = signal.score.liquidity_score
    volatility_penalty = signal.score.volatility_penalty
    if tier in {"High Beta", "Meme / Narrative"}:
        return "⚠️ Higher volatility symbol. Use smaller risk."
    if liquidity < Decimal("60"):
        return "⚠️ Liquidity is below ideal levels. Be strict with entries."
    if volatility_penalty >= Decimal("7"):
        return "⚠️ Volatility is elevated. Keep position sizing conservative."
    if signal.score.game_optimal_score >= 75:
        return "⭐ Strong setup, but wait for price discipline around entry."
    return "⚠️ Follow the risk plan and avoid chasing price."


def _format_price(value: Decimal) -> str:
    numeric = _decimal(value)
    absolute = abs(numeric)
    if absolute >= Decimal("100"):
        quantum = "0.01"
    elif absolute >= Decimal("1"):
        quantum = "0.001"
    elif absolute >= Decimal("0.01"):
        quantum = "0.0001"
    else:
        quantum = "0.000001"
    return _format_decimal(numeric, quantum)


def _format_decimal(value: Decimal, quantum: str) -> str:
    numeric = _decimal(value)
    quantized = numeric.quantize(Decimal(quantum), rounding=ROUND_HALF_UP)
    return f"{quantized:f}"


def _format_percent(value: Decimal) -> str:
    return f"{_format_decimal(value, '0.01')}%"


def _format_probability(value: Decimal) -> str:
    return f"{_format_decimal(_decimal(value) * Decimal('100'), '0.1')}%"


def _format_r(value: Decimal) -> str:
    numeric = _decimal(value)
    prefix = "+" if numeric > 0 else ""
    return f"{prefix}{_format_decimal(numeric, '0.01')}R"


def _format_score(value: Decimal) -> str:
    return _format_decimal(value, "0.1")


def _decimal(value: Decimal) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal("0")


def _code(value: object) -> str:
    return f"<code>{html_escape(value)}</code>"


def _join(lines: list[str]) -> str:
    return "\n".join(lines)


def _limit_text(message: str) -> str:
    if len(message) <= MAX_TELEGRAM_TEXT_LENGTH:
        return message
    return message[: MAX_TELEGRAM_TEXT_LENGTH - 1]


def _hard_trim_preserving_disclaimer(message: str, disclaimer: str) -> str:
    suffix = f"\n\n<i>{disclaimer}</i>"
    available = MAX_TELEGRAM_TEXT_LENGTH - len(suffix)
    if available <= 0:
        return f"<i>{html_escape(disclaimer)}</i>"[:MAX_TELEGRAM_TEXT_LENGTH]
    return f"{message[:available].rstrip()}{suffix}"
