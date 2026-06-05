from sqlalchemy import Numeric, UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB

from app.db.models import Base, Signal


def test_model_metadata_contains_required_tables() -> None:
    expected = {
        "admin_audit_logs",
        "candles",
        "tickers",
        "signals",
        "signal_results",
        "model_versions",
        "daily_summaries",
        "bot_events",
        "app_settings",
        "symbol_universe",
        "strategy_state",
        "users",
        "user_access_settings",
        "user_risk_settings",
    }
    assert expected <= set(Base.metadata.tables)


def test_required_unique_constraints_exist() -> None:
    constraints = {
        table.name: {
            tuple(constraint.columns.keys())
            for constraint in table.constraints
            if isinstance(constraint, UniqueConstraint)
        }
        for table in Base.metadata.tables.values()
    }
    assert ("symbol", "timeframe", "open_time") in constraints["candles"]
    assert ("symbol",) in constraints["tickers"]
    assert (
        "symbol",
        "timeframe",
        "strategy",
        "direction",
        "candle_open_time",
    ) in constraints["signals"]
    assert ("strategy", "symbol", "timeframe") in constraints["strategy_state"]
    assert ("signal_id",) in constraints["signal_results"]
    assert ("version",) in constraints["model_versions"]
    assert ("date",) in constraints["daily_summaries"]
    assert ("user_id",) in constraints["user_access_settings"]
    assert ("user_id",) in constraints["user_risk_settings"]


def test_jsonb_columns_exist_for_flexible_payloads() -> None:
    dialect = postgresql.dialect()
    expected = {
        ("signals", "payload"),
        ("signals", "indicators"),
        ("signals", "scoring_breakdown"),
        ("model_versions", "metrics_json"),
        ("model_versions", "parameters_json"),
        ("daily_summaries", "summary_json"),
        ("bot_events", "payload"),
        ("app_settings", "value"),
        ("strategy_state", "state"),
        ("user_risk_settings", "allowed_symbols"),
        ("admin_audit_logs", "before_value"),
        ("admin_audit_logs", "after_value"),
        ("admin_audit_logs", "metadata"),
    }
    for table_name, column_name in expected:
        column = Base.metadata.tables[table_name].columns[column_name]
        assert isinstance(column.type.dialect_impl(dialect), JSONB)


def test_numeric_columns_exist_for_price_and_risk_values() -> None:
    for column_name in [
        "entry_price",
        "stop_loss",
        "take_profit_1",
        "risk_per_unit",
        "risk_reward_1",
        "suggested_risk_pct",
        "expected_value_r",
        "kelly_fraction",
    ]:
        assert isinstance(Signal.__table__.columns[column_name].type, Numeric)
