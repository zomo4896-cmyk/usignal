"""initial database schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-06-04
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def id_col() -> sa.Column:
    return sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True)


def created_col(name: str) -> sa.Column:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "candles",
        id_col(),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("timeframe", sa.Text(), nullable=False),
        sa.Column("open_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("close_time", sa.DateTime(timezone=True)),
        sa.Column("open", sa.Numeric(), nullable=False),
        sa.Column("high", sa.Numeric(), nullable=False),
        sa.Column("low", sa.Numeric(), nullable=False),
        sa.Column("close", sa.Numeric(), nullable=False),
        sa.Column("base_volume", sa.Numeric()),
        sa.Column("quote_volume", sa.Numeric()),
        sa.Column("source", sa.Text(), server_default=sa.text("'bitunix'"), nullable=False),
        sa.Column("is_closed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        created_col("created_at"),
        created_col("updated_at"),
        sa.UniqueConstraint("symbol", "timeframe", "open_time", name="uq_candles_symbol_tf_open"),
    )
    op.create_index(
        "candles_symbol_timeframe_open_time_desc_idx",
        "candles",
        ["symbol", "timeframe", sa.text("open_time DESC")],
    )
    op.create_index("candles_open_time_idx", "candles", ["open_time"])

    op.create_table(
        "tickers",
        id_col(),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("last_price", sa.Numeric()),
        sa.Column("mark_price", sa.Numeric()),
        sa.Column("high_24h", sa.Numeric()),
        sa.Column("low_24h", sa.Numeric()),
        sa.Column("base_volume_24h", sa.Numeric()),
        sa.Column("quote_volume_24h", sa.Numeric()),
        sa.Column("change_24h", sa.Numeric()),
        sa.Column("event_time", sa.DateTime(timezone=True)),
        created_col("created_at"),
        created_col("updated_at"),
        sa.UniqueConstraint("symbol", name="uq_tickers_symbol"),
    )

    op.create_table(
        "signals",
        id_col(),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("timeframe", sa.Text(), nullable=False),
        sa.Column("strategy", sa.Text(), nullable=False),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("entry_price", sa.Numeric(), nullable=False),
        sa.Column("stop_loss", sa.Numeric(), nullable=False),
        sa.Column("take_profit_1", sa.Numeric(), nullable=False),
        sa.Column("take_profit_2", sa.Numeric(), nullable=False),
        sa.Column("take_profit_3", sa.Numeric()),
        sa.Column("invalidation_price", sa.Numeric()),
        sa.Column("risk_per_unit", sa.Numeric(), nullable=False),
        sa.Column("reward_1_per_unit", sa.Numeric(), nullable=False),
        sa.Column("reward_2_per_unit", sa.Numeric(), nullable=False),
        sa.Column("reward_3_per_unit", sa.Numeric()),
        sa.Column("risk_reward_1", sa.Numeric(), nullable=False),
        sa.Column("risk_reward_2", sa.Numeric(), nullable=False),
        sa.Column("risk_reward_3", sa.Numeric()),
        sa.Column("suggested_risk_pct", sa.Numeric(), nullable=False),
        sa.Column("max_risk_pct", sa.Numeric(), nullable=False),
        sa.Column("confidence_score", sa.Integer(), nullable=False),
        sa.Column("confidence_label", sa.Text(), nullable=False),
        sa.Column("game_optimal_score", sa.Integer(), nullable=False),
        sa.Column("game_optimal_label", sa.Text(), nullable=False),
        sa.Column("expected_value_r", sa.Numeric(), nullable=False),
        sa.Column("edge_estimate", sa.Numeric(), nullable=False),
        sa.Column("estimated_win_probability", sa.Numeric(), nullable=False),
        sa.Column("payoff_ratio", sa.Numeric(), nullable=False),
        sa.Column("kelly_fraction", sa.Numeric(), nullable=False),
        sa.Column("fractional_kelly", sa.Numeric(), nullable=False),
        sa.Column("regret_score", sa.Numeric(), nullable=False),
        sa.Column("ruin_risk_score", sa.Numeric(), nullable=False),
        sa.Column("volatility_penalty", sa.Numeric(), nullable=False),
        sa.Column("liquidity_score", sa.Numeric(), nullable=False),
        sa.Column("confluence_score", sa.Numeric(), nullable=False),
        sa.Column("regime_score", sa.Numeric(), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("indicators", postgresql.JSONB(), nullable=False),
        sa.Column("scoring_breakdown", postgresql.JSONB(), nullable=False),
        sa.Column("candle_open_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'NEW'"), nullable=False),
        sa.Column("telegram_message_id", sa.Text()),
        sa.Column("error_message", sa.Text()),
        created_col("created_at"),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("direction in ('LONG', 'SHORT')", name="ck_signals_direction"),
        sa.CheckConstraint(
            "status in ('NEW', 'SENT', 'SUPPRESSED', 'SUPPRESSED_DUPLICATE', "
            "'SUPPRESSED_LOW_SCORE', 'SUPPRESSED_LOW_LIQUIDITY', 'ERROR')",
            name="ck_signals_status",
        ),
        sa.UniqueConstraint(
            "symbol",
            "timeframe",
            "strategy",
            "direction",
            "candle_open_time",
            name="uq_signals_candle",
        ),
    )
    op.create_index(
        "signals_symbol_timeframe_created_at_desc_idx",
        "signals",
        ["symbol", "timeframe", sa.text("created_at DESC")],
    )
    op.create_index("signals_created_at_idx", "signals", [sa.text("created_at DESC")])
    op.create_index("signals_status_idx", "signals", ["status"])
    op.create_index(
        "signals_game_optimal_score_idx", "signals", [sa.text("game_optimal_score DESC")]
    )
    op.create_index("signals_confidence_score_idx", "signals", [sa.text("confidence_score DESC")])

    op.create_table(
        "bot_events",
        id_col(),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("severity", sa.Text(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB()),
        created_col("created_at"),
    )
    op.create_index("bot_events_created_at_desc_idx", "bot_events", [sa.text("created_at DESC")])
    op.create_index(
        "bot_events_severity_created_at_idx",
        "bot_events",
        ["severity", sa.text("created_at DESC")],
    )

    op.create_table(
        "app_settings",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        created_col("updated_at"),
    )

    op.create_table(
        "symbol_universe",
        id_col(),
        sa.Column("symbol", sa.Text(), unique=True, nullable=False),
        sa.Column("base_asset", sa.Text(), nullable=False),
        sa.Column("quote_asset", sa.Text(), server_default=sa.text("'USDT'"), nullable=False),
        sa.Column("is_approved", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "is_supported_by_bitunix", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("symbol_status", sa.Text()),
        sa.Column("quote_volume_24h", sa.Numeric()),
        sa.Column("base_volume_24h", sa.Numeric()),
        sa.Column("liquidity_score", sa.Numeric()),
        sa.Column("risk_tier", sa.Text()),
        sa.Column("reason", sa.Text()),
        created_col("created_at"),
        created_col("updated_at"),
    )

    op.create_table(
        "strategy_state",
        id_col(),
        sa.Column("strategy", sa.Text(), nullable=False),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("timeframe", sa.Text(), nullable=False),
        sa.Column("state", postgresql.JSONB(), nullable=False),
        created_col("updated_at"),
        sa.UniqueConstraint("strategy", "symbol", "timeframe", name="uq_strategy_state_key"),
    )


def downgrade() -> None:
    op.drop_table("strategy_state")
    op.drop_table("symbol_universe")
    op.drop_table("app_settings")
    op.drop_index("bot_events_severity_created_at_idx", table_name="bot_events")
    op.drop_index("bot_events_created_at_desc_idx", table_name="bot_events")
    op.drop_table("bot_events")
    op.drop_index("signals_confidence_score_idx", table_name="signals")
    op.drop_index("signals_game_optimal_score_idx", table_name="signals")
    op.drop_index("signals_status_idx", table_name="signals")
    op.drop_index("signals_created_at_idx", table_name="signals")
    op.drop_index("signals_symbol_timeframe_created_at_desc_idx", table_name="signals")
    op.drop_table("signals")
    op.drop_table("tickers")
    op.drop_index("candles_open_time_idx", table_name="candles")
    op.drop_index("candles_symbol_timeframe_open_time_desc_idx", table_name="candles")
    op.drop_table("candles")
