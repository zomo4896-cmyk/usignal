from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    desc,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class SignalDirection(StrEnum):
    LONG = "LONG"
    SHORT = "SHORT"


class SignalStatus(StrEnum):
    CANDIDATE = "CANDIDATE"
    NEW = "NEW"
    SENT = "SENT"
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    EXPIRED = "EXPIRED"
    REJECTED = "REJECTED"
    SUPPRESSED = "SUPPRESSED"
    SUPPRESSED_DUPLICATE = "SUPPRESSED_DUPLICATE"
    SUPPRESSED_LOW_SCORE = "SUPPRESSED_LOW_SCORE"
    SUPPRESSED_LOW_LIQUIDITY = "SUPPRESSED_LOW_LIQUIDITY"
    ERROR = "ERROR"


class SignalOutcome(StrEnum):
    WIN = "WIN"
    LOSS = "LOSS"
    BREAKEVEN = "BREAKEVEN"
    EXPIRED = "EXPIRED"
    OPEN = "OPEN"
    INVALIDATED = "INVALIDATED"


json_type = JSON().with_variant(JSONB, "postgresql")
id_type = BigInteger().with_variant(Integer, "sqlite")


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Candle(Base, TimestampMixin):
    __tablename__ = "candles"
    __table_args__ = (
        UniqueConstraint("symbol", "timeframe", "open_time", name="uq_candles_symbol_tf_open"),
        Index(
            "candles_symbol_timeframe_open_time_desc_idx", "symbol", "timeframe", desc("open_time")
        ),
        Index("candles_open_time_idx", "open_time"),
    )

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    timeframe: Mapped[str] = mapped_column(Text, nullable=False)
    open_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    close_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    open: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    high: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    low: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    close: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    base_volume: Mapped[Decimal | None] = mapped_column(Numeric)
    quote_volume: Mapped[Decimal | None] = mapped_column(Numeric)
    source: Mapped[str] = mapped_column(
        Text, server_default="bitunix", default="bitunix", nullable=False
    )
    is_closed: Mapped[bool] = mapped_column(
        Boolean, server_default="false", default=False, nullable=False
    )


class Ticker(Base, TimestampMixin):
    __tablename__ = "tickers"
    __table_args__ = (UniqueConstraint("symbol", name="uq_tickers_symbol"),)

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    last_price: Mapped[Decimal | None] = mapped_column(Numeric)
    mark_price: Mapped[Decimal | None] = mapped_column(Numeric)
    high_24h: Mapped[Decimal | None] = mapped_column(Numeric)
    low_24h: Mapped[Decimal | None] = mapped_column(Numeric)
    base_volume_24h: Mapped[Decimal | None] = mapped_column(Numeric)
    quote_volume_24h: Mapped[Decimal | None] = mapped_column(Numeric)
    change_24h: Mapped[Decimal | None] = mapped_column(Numeric)
    event_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Signal(Base):
    __tablename__ = "signals"
    __table_args__ = (
        UniqueConstraint(
            "symbol",
            "timeframe",
            "strategy",
            "direction",
            "candle_open_time",
            name="uq_signals_candle",
        ),
        CheckConstraint("direction in ('LONG', 'SHORT')", name="ck_signals_direction"),
        CheckConstraint(
            "status in ('CANDIDATE', 'NEW', 'SENT', 'OPEN', 'CLOSED', 'EXPIRED', "
            "'REJECTED', 'SUPPRESSED', 'SUPPRESSED_DUPLICATE', 'SUPPRESSED_LOW_SCORE', "
            "'SUPPRESSED_LOW_LIQUIDITY', 'ERROR')",
            name="ck_signals_status",
        ),
        Index(
            "signals_symbol_timeframe_created_at_desc_idx",
            "symbol",
            "timeframe",
            desc("created_at"),
        ),
        Index("signals_created_at_idx", desc("created_at")),
        Index("signals_status_idx", "status"),
        Index("signals_game_optimal_score_idx", desc("game_optimal_score")),
        Index("signals_confidence_score_idx", desc("confidence_score")),
    )

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    timeframe: Mapped[str] = mapped_column(Text, nullable=False)
    strategy: Mapped[str] = mapped_column(Text, nullable=False)
    direction: Mapped[str] = mapped_column(Text, nullable=False)
    entry_price: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    stop_loss: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    take_profit_1: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    take_profit_2: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    take_profit_3: Mapped[Decimal | None] = mapped_column(Numeric)
    invalidation_price: Mapped[Decimal | None] = mapped_column(Numeric)
    risk_per_unit: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    reward_1_per_unit: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    reward_2_per_unit: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    reward_3_per_unit: Mapped[Decimal | None] = mapped_column(Numeric)
    risk_reward_1: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    risk_reward_2: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    risk_reward_3: Mapped[Decimal | None] = mapped_column(Numeric)
    suggested_risk_pct: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    max_risk_pct: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    confidence_score: Mapped[int] = mapped_column(nullable=False)
    confidence_label: Mapped[str] = mapped_column(Text, nullable=False)
    game_optimal_score: Mapped[int] = mapped_column(nullable=False)
    game_optimal_label: Mapped[str] = mapped_column(Text, nullable=False)
    expected_value_r: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    edge_estimate: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    estimated_win_probability: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    payoff_ratio: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    kelly_fraction: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    fractional_kelly: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    regret_score: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    ruin_risk_score: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    volatility_penalty: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    liquidity_score: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    confluence_score: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    regime_score: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    quality_score: Mapped[Decimal | None] = mapped_column(Numeric)
    min_quality_score: Mapped[Decimal | None] = mapped_column(Numeric)
    model_version: Mapped[str] = mapped_column(
        Text, server_default="rule_goss_v1", default="rule_goss_v1", nullable=False
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(json_type, nullable=False, default=dict)
    indicators: Mapped[dict[str, Any]] = mapped_column(json_type, nullable=False, default=dict)
    scoring_breakdown: Mapped[dict[str, Any]] = mapped_column(
        json_type, nullable=False, default=dict
    )
    candle_open_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=SignalStatus.NEW.value, default=SignalStatus.NEW.value
    )
    telegram_message_id: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SignalResult(Base):
    __tablename__ = "signal_results"
    __table_args__ = (
        UniqueConstraint("signal_id", name="uq_signal_results_signal_id"),
        CheckConstraint(
            "outcome in ('WIN', 'LOSS', 'BREAKEVEN', 'EXPIRED', 'OPEN', 'INVALIDATED')",
            name="ck_signal_results_outcome",
        ),
        Index("signal_results_checked_at_idx", desc("checked_at")),
        Index("signal_results_outcome_idx", "outcome"),
    )

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    signal_id: Mapped[int] = mapped_column(
        ForeignKey("signals.id", ondelete="CASCADE"), nullable=False
    )
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    entry_triggered: Mapped[bool] = mapped_column(
        Boolean, server_default="false", default=False, nullable=False
    )
    entry_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    exit_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    exit_price: Mapped[Decimal | None] = mapped_column(Numeric)
    r_multiple: Mapped[Decimal | None] = mapped_column(Numeric)
    pnl_percent: Mapped[Decimal | None] = mapped_column(Numeric)
    mfe: Mapped[Decimal | None] = mapped_column(Numeric)
    mae: Mapped[Decimal | None] = mapped_column(Numeric)
    fees_estimate: Mapped[Decimal | None] = mapped_column(Numeric)
    slippage_estimate: Mapped[Decimal | None] = mapped_column(Numeric)
    candles_checked: Mapped[int] = mapped_column(
        Integer, server_default="0", default=0, nullable=False
    )
    reconciliation_notes: Mapped[str | None] = mapped_column(Text)


class ModelVersion(Base):
    __tablename__ = "model_versions"
    __table_args__ = (
        UniqueConstraint("version", name="uq_model_versions_version"),
        Index("model_versions_active_idx", "active"),
        Index("model_versions_created_at_idx", desc("created_at")),
    )

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    version: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    training_start_date: Mapped[date | None] = mapped_column(Date)
    training_end_date: Mapped[date | None] = mapped_column(Date)
    metrics_json: Mapped[dict[str, Any]] = mapped_column(json_type, nullable=False, default=dict)
    parameters_json: Mapped[dict[str, Any]] = mapped_column(json_type, nullable=False, default=dict)
    artifact_path: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(
        Boolean, server_default="false", default=False, nullable=False
    )


class DailySummary(Base):
    __tablename__ = "daily_summaries"
    __table_args__ = (
        UniqueConstraint("date", name="uq_daily_summaries_date"),
        Index("daily_summaries_generated_at_idx", desc("generated_at")),
    )

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    total_candidates: Mapped[int] = mapped_column(
        Integer, server_default="0", default=0, nullable=False
    )
    published_signals: Mapped[int] = mapped_column(
        Integer, server_default="0", default=0, nullable=False
    )
    rejected_signals: Mapped[int] = mapped_column(
        Integer, server_default="0", default=0, nullable=False
    )
    resolved_signals: Mapped[int] = mapped_column(
        Integer, server_default="0", default=0, nullable=False
    )
    wins: Mapped[int] = mapped_column(Integer, server_default="0", default=0, nullable=False)
    losses: Mapped[int] = mapped_column(Integer, server_default="0", default=0, nullable=False)
    breakevens: Mapped[int] = mapped_column(Integer, server_default="0", default=0, nullable=False)
    expired: Mapped[int] = mapped_column(Integer, server_default="0", default=0, nullable=False)
    open_signals: Mapped[int] = mapped_column(
        Integer, server_default="0", default=0, nullable=False
    )
    win_rate: Mapped[Decimal] = mapped_column(
        Numeric, server_default="0", default=Decimal("0"), nullable=False
    )
    average_rr: Mapped[Decimal] = mapped_column(
        Numeric, server_default="0", default=Decimal("0"), nullable=False
    )
    average_expected_ev: Mapped[Decimal] = mapped_column(
        Numeric, server_default="0", default=Decimal("0"), nullable=False
    )
    realized_ev: Mapped[Decimal] = mapped_column(
        Numeric, server_default="0", default=Decimal("0"), nullable=False
    )
    total_r: Mapped[Decimal] = mapped_column(
        Numeric, server_default="0", default=Decimal("0"), nullable=False
    )
    summary_json: Mapped[dict[str, Any]] = mapped_column(json_type, nullable=False, default=dict)


class BotEvent(Base):
    __tablename__ = "bot_events"
    __table_args__ = (
        Index("bot_events_created_at_desc_idx", desc("created_at")),
        Index("bot_events_severity_created_at_idx", "severity", desc("created_at")),
    )

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(Text, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any] | None] = mapped_column(json_type)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(json_type, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class User(Base, TimestampMixin):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role in ('user', 'agent', 'partner', 'admin')",
            name="ck_users_role",
        ),
        CheckConstraint(
            "status in ('pending', 'approved', 'rejected', 'suspended', 'blocked', 'paused')",
            name="ck_users_status",
        ),
        Index("users_telegram_username_idx", "telegram_username"),
        Index("users_bitunix_uid_idx", "bitunix_uid"),
        Index("users_referral_code_idx", "referral_code"),
        Index("users_status_created_at_idx", "status", desc("created_at")),
    )

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    telegram_username: Mapped[str | None] = mapped_column(Text)
    display_name: Mapped[str | None] = mapped_column(Text)
    phone_number: Mapped[str | None] = mapped_column(Text)
    bitunix_uid: Mapped[str | None] = mapped_column(Text, unique=True)
    bitunix_api_verified: Mapped[bool] = mapped_column(
        Boolean, server_default="false", default=False, nullable=False
    )
    risk_disclaimer_accepted: Mapped[bool] = mapped_column(
        Boolean, server_default="false", default=False, nullable=False
    )
    role: Mapped[str] = mapped_column(Text, server_default="user", default="user", nullable=False)
    status: Mapped[str] = mapped_column(
        Text, server_default="pending", default="pending", nullable=False
    )
    assigned_partner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    referral_code: Mapped[str | None] = mapped_column(Text, unique=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    suspended_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    subscription_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    daily_signal_count: Mapped[int] = mapped_column(
        Integer, server_default="0", default=0, nullable=False
    )
    daily_signal_count_date: Mapped[date | None] = mapped_column(Date)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)


class TradingAccount(Base, TimestampMixin):
    __tablename__ = "trading_accounts"
    __table_args__ = (
        UniqueConstraint("user_id", "account_name", name="uq_trading_accounts_user_name"),
        CheckConstraint("current_balance > 0", name="ck_trading_accounts_balance_positive"),
        CheckConstraint("leverage > 0", name="ck_trading_accounts_leverage_positive"),
        CheckConstraint(
            "max_trade_amount_after_leverage > 0",
            name="ck_trading_accounts_max_trade_positive",
        ),
        CheckConstraint(
            "status in ('active', 'disabled', 'deleted')",
            name="ck_trading_accounts_status",
        ),
        Index("trading_accounts_user_status_idx", "user_id", "status"),
    )

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    account_name: Mapped[str] = mapped_column(Text, nullable=False)
    exchange_name: Mapped[str | None] = mapped_column(Text)
    current_balance: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    leverage: Mapped[int] = mapped_column(Integer, nullable=False)
    max_trade_amount_after_leverage: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, server_default="active", default="active", nullable=False
    )
    balance_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    balance_update_required: Mapped[bool] = mapped_column(
        Boolean, server_default="false", default=False, nullable=False
    )


class BalanceHistory(Base):
    __tablename__ = "balance_history"
    __table_args__ = (
        CheckConstraint("old_balance > 0", name="ck_balance_history_old_positive"),
        CheckConstraint("new_balance > 0", name="ck_balance_history_new_positive"),
        CheckConstraint(
            "reason in ('manual_update', 'after_tp', 'after_sl', 'admin_adjustment')",
            name="ck_balance_history_reason",
        ),
        Index("balance_history_account_created_idx", "account_id", desc("created_at")),
    )

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("trading_accounts.id", ondelete="CASCADE"), nullable=False
    )
    old_balance: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    new_balance: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    related_trade_id: Mapped[int | None] = mapped_column(ForeignKey("trades.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Trade(Base, TimestampMixin):
    __tablename__ = "trades"
    __table_args__ = (
        CheckConstraint("side in ('LONG', 'SHORT')", name="ck_trades_side"),
        CheckConstraint(
            "status in ('pending', 'active', 'tp1_hit', 'tp2_hit', 'tp3_hit', "
            "'sl_hit', 'closed', 'cancelled', 'expired')",
            name="ck_trades_status",
        ),
        Index("trades_user_status_idx", "user_id", "status"),
        Index("trades_account_status_idx", "account_id", "status"),
    )

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("trading_accounts.id", ondelete="CASCADE"), nullable=False
    )
    signal_id: Mapped[int] = mapped_column(ForeignKey("signals.id"), nullable=False)
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    side: Mapped[str] = mapped_column(Text, nullable=False)
    entry_price: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    stop_loss: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    tp1: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    tp2: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    tp3: Mapped[Decimal | None] = mapped_column(Numeric)
    leverage: Mapped[int] = mapped_column(Integer, nullable=False)
    position_size_after_leverage: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    margin_used: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, server_default="active", default="active", nullable=False
    )
    result: Mapped[str | None] = mapped_column(Text)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_checked_price: Mapped[Decimal | None] = mapped_column(Numeric)


class SignalDeliveryLog(Base):
    __tablename__ = "signal_delivery_logs"
    __table_args__ = (
        Index("signal_delivery_logs_user_created_idx", "user_id", desc("created_at")),
        Index("signal_delivery_logs_signal_idx", "signal_id"),
    )

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    account_id: Mapped[int] = mapped_column(ForeignKey("trading_accounts.id"), nullable=False)
    signal_id: Mapped[int] = mapped_column(ForeignKey("signals.id"), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_: Mapped[dict[str, Any] | None] = mapped_column("metadata", json_type)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UserAccessSettings(Base, TimestampMixin):
    __tablename__ = "user_access_settings"
    __table_args__ = (UniqueConstraint("user_id", name="uq_user_access_settings_user_id"),)

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    dashboard_access: Mapped[bool] = mapped_column(
        Boolean, server_default="false", default=False, nullable=False
    )
    signal_access: Mapped[bool] = mapped_column(
        Boolean, server_default="true", default=True, nullable=False
    )
    autotrade_access: Mapped[bool] = mapped_column(
        Boolean, server_default="false", default=False, nullable=False
    )
    one_click_trade: Mapped[bool] = mapped_column(
        Boolean, server_default="false", default=False, nullable=False
    )
    lembu_mode_access: Mapped[bool] = mapped_column(
        Boolean, server_default="false", default=False, nullable=False
    )
    analytics_access: Mapped[bool] = mapped_column(
        Boolean, server_default="true", default=True, nullable=False
    )
    game_ui_access: Mapped[bool] = mapped_column(
        Boolean, server_default="false", default=False, nullable=False
    )
    partner_portal_access: Mapped[bool] = mapped_column(
        Boolean, server_default="false", default=False, nullable=False
    )
    admin_panel_access: Mapped[bool] = mapped_column(
        Boolean, server_default="false", default=False, nullable=False
    )
    telegram_alerts: Mapped[bool] = mapped_column(
        Boolean, server_default="true", default=True, nullable=False
    )


class UserRiskSettings(Base, TimestampMixin):
    __tablename__ = "user_risk_settings"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_user_risk_settings_user_id"),
        CheckConstraint(
            "signal_mode in ('conservative', 'balanced', 'aggressive')",
            name="ck_user_risk_signal_mode",
        ),
        CheckConstraint(
            "trade_mode in ('paper', 'signal_only', 'one_click_trade', 'autotrade')",
            name="ck_user_risk_trade_mode",
        ),
    )

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    risk_per_trade_percent: Mapped[Decimal] = mapped_column(
        Numeric, server_default="1", default=Decimal("1"), nullable=False
    )
    max_daily_loss_percent: Mapped[Decimal] = mapped_column(
        Numeric, server_default="5", default=Decimal("5"), nullable=False
    )
    max_open_positions: Mapped[int] = mapped_column(
        Integer, server_default="3", default=3, nullable=False
    )
    allowed_symbols: Mapped[list[str]] = mapped_column(json_type, nullable=False, default=list)
    signal_mode: Mapped[str] = mapped_column(
        Text, server_default="conservative", default="conservative", nullable=False
    )
    trade_mode: Mapped[str] = mapped_column(
        Text, server_default="paper", default="paper", nullable=False
    )


class AdminAuditLog(Base):
    __tablename__ = "admin_audit_logs"
    __table_args__ = (
        Index("admin_audit_logs_created_at_idx", desc("created_at")),
        Index("admin_audit_logs_target_user_id_idx", "target_user_id"),
        Index("admin_audit_logs_admin_telegram_id_idx", "admin_telegram_id"),
    )

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    admin_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    admin_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(Text, nullable=False)
    target_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    before_value: Mapped[dict[str, Any] | None] = mapped_column(json_type)
    after_value: Mapped[dict[str, Any] | None] = mapped_column(json_type)
    reason: Mapped[str | None] = mapped_column(Text)
    metadata_: Mapped[dict[str, Any] | None] = mapped_column("metadata", json_type)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SymbolUniverse(Base, TimestampMixin):
    __tablename__ = "symbol_universe"

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    symbol: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    base_asset: Mapped[str] = mapped_column(Text, nullable=False)
    quote_asset: Mapped[str] = mapped_column(
        Text, server_default="USDT", default="USDT", nullable=False
    )
    is_approved: Mapped[bool] = mapped_column(
        Boolean, server_default="true", default=True, nullable=False
    )
    is_supported_by_bitunix: Mapped[bool] = mapped_column(
        Boolean, server_default="false", default=False, nullable=False
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, server_default="false", default=False, nullable=False
    )
    symbol_status: Mapped[str | None] = mapped_column(Text)
    quote_volume_24h: Mapped[Decimal | None] = mapped_column(Numeric)
    base_volume_24h: Mapped[Decimal | None] = mapped_column(Numeric)
    liquidity_score: Mapped[Decimal | None] = mapped_column(Numeric)
    risk_tier: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)


class StrategyState(Base):
    __tablename__ = "strategy_state"
    __table_args__ = (
        UniqueConstraint("strategy", "symbol", "timeframe", name="uq_strategy_state_key"),
    )

    id: Mapped[int] = mapped_column(id_type, primary_key=True)
    strategy: Mapped[str] = mapped_column(Text, nullable=False)
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    timeframe: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[dict[str, Any]] = mapped_column(json_type, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
