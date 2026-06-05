"""button first account signal mvp

Revision ID: 0003_account_signal_mvp
Revises: 0002_admin_user_management
Create Date: 2026-06-04
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0003_account_signal_mvp"
down_revision = "0002_admin_user_management"
branch_labels = None
depends_on = None


def id_col() -> sa.Column:
    return sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True)


def created_col(name: str) -> sa.Column:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def updated_col() -> sa.Column:
    return sa.Column(
        "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.drop_constraint("ck_users_status", "users", type_="check")
    op.create_check_constraint(
        "ck_users_status",
        "users",
        "status in ('pending', 'approved', 'rejected', 'suspended', 'blocked', 'paused')",
    )
    op.add_column("users", sa.Column("subscription_expires_at", sa.DateTime(timezone=True)))
    op.add_column(
        "users",
        sa.Column("daily_signal_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column("users", sa.Column("daily_signal_count_date", sa.Date()))
    op.add_column("users", sa.Column("last_seen_at", sa.DateTime(timezone=True)))

    op.create_table(
        "trading_accounts",
        id_col(),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("account_name", sa.Text(), nullable=False),
        sa.Column("exchange_name", sa.Text()),
        sa.Column("current_balance", sa.Numeric(), nullable=False),
        sa.Column("leverage", sa.Integer(), nullable=False),
        sa.Column("max_trade_amount_after_leverage", sa.Numeric(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column("balance_updated_at", sa.DateTime(timezone=True)),
        sa.Column(
            "balance_update_required",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        created_col("created_at"),
        updated_col(),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "account_name", name="uq_trading_accounts_user_name"),
        sa.CheckConstraint("current_balance > 0", name="ck_trading_accounts_balance_positive"),
        sa.CheckConstraint("leverage > 0", name="ck_trading_accounts_leverage_positive"),
        sa.CheckConstraint(
            "max_trade_amount_after_leverage > 0", name="ck_trading_accounts_max_trade_positive"
        ),
        sa.CheckConstraint(
            "status in ('active', 'disabled', 'deleted')", name="ck_trading_accounts_status"
        ),
    )
    op.create_index(
        "trading_accounts_user_status_idx", "trading_accounts", ["user_id", "status"]
    )

    op.create_table(
        "trades",
        id_col(),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("signal_id", sa.BigInteger(), nullable=False),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("side", sa.Text(), nullable=False),
        sa.Column("entry_price", sa.Numeric(), nullable=False),
        sa.Column("stop_loss", sa.Numeric(), nullable=False),
        sa.Column("tp1", sa.Numeric(), nullable=False),
        sa.Column("tp2", sa.Numeric(), nullable=False),
        sa.Column("tp3", sa.Numeric()),
        sa.Column("leverage", sa.Integer(), nullable=False),
        sa.Column("position_size_after_leverage", sa.Numeric(), nullable=False),
        sa.Column("margin_used", sa.Numeric(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column("result", sa.Text()),
        created_col("opened_at"),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("last_checked_price", sa.Numeric()),
        created_col("created_at"),
        updated_col(),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["account_id"], ["trading_accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["signal_id"], ["signals.id"]),
        sa.CheckConstraint("side in ('LONG', 'SHORT')", name="ck_trades_side"),
        sa.CheckConstraint(
            "status in ('pending', 'active', 'tp1_hit', 'tp2_hit', 'tp3_hit', "
            "'sl_hit', 'closed', 'cancelled', 'expired')",
            name="ck_trades_status",
        ),
    )
    op.create_index("trades_user_status_idx", "trades", ["user_id", "status"])
    op.create_index("trades_account_status_idx", "trades", ["account_id", "status"])

    op.create_table(
        "balance_history",
        id_col(),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("old_balance", sa.Numeric(), nullable=False),
        sa.Column("new_balance", sa.Numeric(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("related_trade_id", sa.BigInteger()),
        created_col("created_at"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["account_id"], ["trading_accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["related_trade_id"], ["trades.id"]),
        sa.CheckConstraint("old_balance > 0", name="ck_balance_history_old_positive"),
        sa.CheckConstraint("new_balance > 0", name="ck_balance_history_new_positive"),
        sa.CheckConstraint(
            "reason in ('manual_update', 'after_tp', 'after_sl', 'admin_adjustment')",
            name="ck_balance_history_reason",
        ),
    )
    op.create_index(
        "balance_history_account_created_idx",
        "balance_history",
        ["account_id", sa.text("created_at DESC")],
    )

    op.create_table(
        "signal_delivery_logs",
        id_col(),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("signal_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("metadata", postgresql.JSONB()),
        created_col("created_at"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["account_id"], ["trading_accounts.id"]),
        sa.ForeignKeyConstraint(["signal_id"], ["signals.id"]),
    )
    op.create_index(
        "signal_delivery_logs_user_created_idx",
        "signal_delivery_logs",
        ["user_id", sa.text("created_at DESC")],
    )
    op.create_index("signal_delivery_logs_signal_idx", "signal_delivery_logs", ["signal_id"])


def downgrade() -> None:
    op.drop_index("signal_delivery_logs_signal_idx", table_name="signal_delivery_logs")
    op.drop_index("signal_delivery_logs_user_created_idx", table_name="signal_delivery_logs")
    op.drop_table("signal_delivery_logs")
    op.drop_index("balance_history_account_created_idx", table_name="balance_history")
    op.drop_table("balance_history")
    op.drop_index("trades_account_status_idx", table_name="trades")
    op.drop_index("trades_user_status_idx", table_name="trades")
    op.drop_table("trades")
    op.drop_index("trading_accounts_user_status_idx", table_name="trading_accounts")
    op.drop_table("trading_accounts")
    op.drop_column("users", "last_seen_at")
    op.drop_column("users", "daily_signal_count_date")
    op.drop_column("users", "daily_signal_count")
    op.drop_column("users", "subscription_expires_at")
    op.drop_constraint("ck_users_status", "users", type_="check")
    op.create_check_constraint(
        "ck_users_status",
        "users",
        "status in ('pending', 'approved', 'rejected', 'suspended')",
    )
