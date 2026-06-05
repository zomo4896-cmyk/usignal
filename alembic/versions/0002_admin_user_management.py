"""admin user management

Revision ID: 0002_admin_user_management
Revises: 0001_initial_schema
Create Date: 2026-06-04
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0002_admin_user_management"
down_revision = "0001_initial_schema"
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
        "users",
        id_col(),
        sa.Column("telegram_id", sa.BigInteger(), unique=True),
        sa.Column("telegram_username", sa.Text()),
        sa.Column("display_name", sa.Text()),
        sa.Column("phone_number", sa.Text()),
        sa.Column("bitunix_uid", sa.Text(), unique=True),
        sa.Column(
            "bitunix_api_verified", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "risk_disclaimer_accepted",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("role", sa.Text(), server_default=sa.text("'user'"), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("assigned_partner_id", sa.BigInteger()),
        sa.Column("referral_code", sa.Text(), unique=True),
        created_col("created_at"),
        created_col("updated_at"),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("approved_by", sa.BigInteger()),
        sa.Column("suspended_at", sa.DateTime(timezone=True)),
        sa.Column("suspended_by", sa.BigInteger()),
        sa.Column("notes", sa.Text()),
        sa.CheckConstraint("role in ('user', 'agent', 'partner', 'admin')", name="ck_users_role"),
        sa.CheckConstraint(
            "status in ('pending', 'approved', 'rejected', 'suspended')",
            name="ck_users_status",
        ),
    )
    op.create_foreign_key(
        "fk_users_assigned_partner_id", "users", "users", ["assigned_partner_id"], ["id"]
    )
    op.create_foreign_key("fk_users_approved_by", "users", "users", ["approved_by"], ["id"])
    op.create_foreign_key("fk_users_suspended_by", "users", "users", ["suspended_by"], ["id"])
    op.create_index("users_telegram_username_idx", "users", ["telegram_username"])
    op.create_index("users_bitunix_uid_idx", "users", ["bitunix_uid"])
    op.create_index("users_referral_code_idx", "users", ["referral_code"])
    op.create_index("users_status_created_at_idx", "users", ["status", sa.text("created_at DESC")])

    op.create_table(
        "user_access_settings",
        id_col(),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "dashboard_access", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("signal_access", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "autotrade_access", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("one_click_trade", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "lembu_mode_access", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("analytics_access", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("game_ui_access", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "partner_portal_access", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "admin_panel_access", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("telegram_alerts", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        created_col("created_at"),
        created_col("updated_at"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", name="uq_user_access_settings_user_id"),
    )

    op.create_table(
        "user_risk_settings",
        id_col(),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "risk_per_trade_percent", sa.Numeric(), server_default=sa.text("1"), nullable=False
        ),
        sa.Column(
            "max_daily_loss_percent", sa.Numeric(), server_default=sa.text("5"), nullable=False
        ),
        sa.Column("max_open_positions", sa.Integer(), server_default=sa.text("3"), nullable=False),
        sa.Column("allowed_symbols", postgresql.JSONB(), nullable=False),
        sa.Column(
            "signal_mode", sa.Text(), server_default=sa.text("'conservative'"), nullable=False
        ),
        sa.Column("trade_mode", sa.Text(), server_default=sa.text("'paper'"), nullable=False),
        created_col("created_at"),
        created_col("updated_at"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", name="uq_user_risk_settings_user_id"),
        sa.CheckConstraint(
            "signal_mode in ('conservative', 'balanced', 'aggressive')",
            name="ck_user_risk_signal_mode",
        ),
        sa.CheckConstraint(
            "trade_mode in ('paper', 'signal_only', 'one_click_trade', 'autotrade')",
            name="ck_user_risk_trade_mode",
        ),
    )

    op.create_table(
        "admin_audit_logs",
        id_col(),
        sa.Column("admin_telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("admin_user_id", sa.BigInteger()),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("target_user_id", sa.BigInteger()),
        sa.Column("before_value", postgresql.JSONB()),
        sa.Column("after_value", postgresql.JSONB()),
        sa.Column("reason", sa.Text()),
        sa.Column("metadata", postgresql.JSONB()),
        created_col("created_at"),
        sa.ForeignKeyConstraint(["admin_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["target_user_id"], ["users.id"]),
    )
    op.create_index(
        "admin_audit_logs_created_at_idx", "admin_audit_logs", [sa.text("created_at DESC")]
    )
    op.create_index("admin_audit_logs_target_user_id_idx", "admin_audit_logs", ["target_user_id"])
    op.create_index(
        "admin_audit_logs_admin_telegram_id_idx", "admin_audit_logs", ["admin_telegram_id"]
    )


def downgrade() -> None:
    op.drop_index("admin_audit_logs_admin_telegram_id_idx", table_name="admin_audit_logs")
    op.drop_index("admin_audit_logs_target_user_id_idx", table_name="admin_audit_logs")
    op.drop_index("admin_audit_logs_created_at_idx", table_name="admin_audit_logs")
    op.drop_table("admin_audit_logs")
    op.drop_table("user_risk_settings")
    op.drop_table("user_access_settings")
    op.drop_index("users_status_created_at_idx", table_name="users")
    op.drop_index("users_referral_code_idx", table_name="users")
    op.drop_index("users_bitunix_uid_idx", table_name="users")
    op.drop_index("users_telegram_username_idx", table_name="users")
    op.drop_table("users")
