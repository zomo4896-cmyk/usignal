"""signal quality learning

Revision ID: 0004_signal_quality_learning
Revises: 0003_account_signal_mvp
Create Date: 2026-06-04
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0004_signal_quality_learning"
down_revision = "0003_account_signal_mvp"
branch_labels = None
depends_on = None


def id_col() -> sa.Column:
    return sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True)


def upgrade() -> None:
    op.drop_constraint("ck_signals_status", "signals", type_="check")
    op.create_check_constraint(
        "ck_signals_status",
        "signals",
        "status in ('CANDIDATE', 'NEW', 'SENT', 'OPEN', 'CLOSED', 'EXPIRED', "
        "'REJECTED', 'SUPPRESSED', 'SUPPRESSED_DUPLICATE', 'SUPPRESSED_LOW_SCORE', "
        "'SUPPRESSED_LOW_LIQUIDITY', 'ERROR')",
    )
    op.add_column("signals", sa.Column("quality_score", sa.Numeric()))
    op.add_column("signals", sa.Column("min_quality_score", sa.Numeric()))
    op.add_column(
        "signals",
        sa.Column(
            "model_version",
            sa.Text(),
            server_default=sa.text("'rule_goss_v1'"),
            nullable=False,
        ),
    )
    op.add_column("signals", sa.Column("rejection_reason", sa.Text()))
    op.add_column("signals", sa.Column("expires_at", sa.DateTime(timezone=True)))

    op.create_table(
        "signal_results",
        id_col(),
        sa.Column("signal_id", sa.BigInteger(), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column(
            "entry_triggered",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("entry_time", sa.DateTime(timezone=True)),
        sa.Column("exit_time", sa.DateTime(timezone=True)),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("exit_price", sa.Numeric()),
        sa.Column("r_multiple", sa.Numeric()),
        sa.Column("pnl_percent", sa.Numeric()),
        sa.Column("mfe", sa.Numeric()),
        sa.Column("mae", sa.Numeric()),
        sa.Column("fees_estimate", sa.Numeric()),
        sa.Column("slippage_estimate", sa.Numeric()),
        sa.Column("candles_checked", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("reconciliation_notes", sa.Text()),
        sa.ForeignKeyConstraint(["signal_id"], ["signals.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("signal_id", name="uq_signal_results_signal_id"),
        sa.CheckConstraint(
            "outcome in ('WIN', 'LOSS', 'BREAKEVEN', 'EXPIRED', 'OPEN', 'INVALIDATED')",
            name="ck_signal_results_outcome",
        ),
    )
    op.create_index("signal_results_checked_at_idx", "signal_results", [sa.text("checked_at DESC")])
    op.create_index("signal_results_outcome_idx", "signal_results", ["outcome"])

    op.create_table(
        "model_versions",
        id_col(),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("training_start_date", sa.Date()),
        sa.Column("training_end_date", sa.Date()),
        sa.Column("metrics_json", postgresql.JSONB(), nullable=False),
        sa.Column("parameters_json", postgresql.JSONB(), nullable=False),
        sa.Column("artifact_path", sa.Text()),
        sa.Column("active", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.UniqueConstraint("version", name="uq_model_versions_version"),
    )
    op.create_index("model_versions_active_idx", "model_versions", ["active"])
    op.create_index("model_versions_created_at_idx", "model_versions", [sa.text("created_at DESC")])
    op.execute(
        "insert into model_versions "
        "(version, metrics_json, parameters_json, active) values "
        "('rule_goss_v1', "
        "'{\"realized_ev\":\"0\",\"win_rate\":\"0\",\"sample_size\":0}', "
        "'{\"scorer\":\"rule_based_goss\"}', true)"
    )

    op.create_table(
        "daily_summaries",
        id_col(),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("total_candidates", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("published_signals", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("rejected_signals", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("resolved_signals", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("wins", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("losses", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("breakevens", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("expired", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("open_signals", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("win_rate", sa.Numeric(), server_default=sa.text("0"), nullable=False),
        sa.Column("average_rr", sa.Numeric(), server_default=sa.text("0"), nullable=False),
        sa.Column("average_expected_ev", sa.Numeric(), server_default=sa.text("0"), nullable=False),
        sa.Column("realized_ev", sa.Numeric(), server_default=sa.text("0"), nullable=False),
        sa.Column("total_r", sa.Numeric(), server_default=sa.text("0"), nullable=False),
        sa.Column("summary_json", postgresql.JSONB(), nullable=False),
        sa.UniqueConstraint("date", name="uq_daily_summaries_date"),
    )
    op.create_index(
        "daily_summaries_generated_at_idx",
        "daily_summaries",
        [sa.text("generated_at DESC")],
    )


def downgrade() -> None:
    op.drop_index("daily_summaries_generated_at_idx", table_name="daily_summaries")
    op.drop_table("daily_summaries")
    op.drop_index("model_versions_created_at_idx", table_name="model_versions")
    op.drop_index("model_versions_active_idx", table_name="model_versions")
    op.drop_table("model_versions")
    op.drop_index("signal_results_outcome_idx", table_name="signal_results")
    op.drop_index("signal_results_checked_at_idx", table_name="signal_results")
    op.drop_table("signal_results")
    op.drop_column("signals", "expires_at")
    op.drop_column("signals", "rejection_reason")
    op.drop_column("signals", "model_version")
    op.drop_column("signals", "min_quality_score")
    op.drop_column("signals", "quality_score")
    op.drop_constraint("ck_signals_status", "signals", type_="check")
    op.create_check_constraint(
        "ck_signals_status",
        "signals",
        "status in ('NEW', 'SENT', 'SUPPRESSED', 'SUPPRESSED_DUPLICATE', "
        "'SUPPRESSED_LOW_SCORE', 'SUPPRESSED_LOW_LIQUIDITY', 'ERROR')",
    )
