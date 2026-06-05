import logging
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import ModelVersion, Signal, SignalOutcome, SignalResult

logger = logging.getLogger(__name__)

SIGNAL_TIME_FEATURES = (
    "confidence_score",
    "game_optimal_score",
    "expected_value_r",
    "estimated_win_probability",
    "payoff_ratio",
    "liquidity_score",
    "confluence_score",
    "regime_score",
    "risk_reward_2",
)


async def train_model_version(
    session: AsyncSession,
    settings: Settings,
    *,
    start_date: date,
    end_date: date,
) -> ModelVersion:
    rows = await _labeled_rows(session, start_date, end_date)
    metrics = _metrics(rows)
    version = f"rule_goss_v1_{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
    model = ModelVersion(
        version=version,
        training_start_date=start_date,
        training_end_date=end_date,
        metrics_json=metrics,
        parameters_json={
            "scorer": "rule_based_goss",
            "features": list(SIGNAL_TIME_FEATURES),
            "min_quality_score": settings.min_quality_score,
            "min_expected_value": settings.min_expected_value,
            "min_probability_win": settings.min_probability_win,
        },
        artifact_path=None,
        active=False,
    )
    session.add(model)
    await session.commit()
    logger.info("model trained", extra={"version": version, "rows": len(rows)})
    return model


async def evaluate_model(
    session: AsyncSession,
    *,
    version: str,
) -> dict[str, Any]:
    model = await _model_by_version(session, version)
    if model is None:
        raise ValueError(f"Unknown model version: {version}")
    rows = await _labeled_rows(
        session,
        model.training_start_date,
        model.training_end_date,
    )
    metrics = _metrics(rows)
    model.metrics_json = {**model.metrics_json, "evaluation": metrics}
    await session.commit()
    logger.info("model evaluated", extra={"version": version, "rows": len(rows)})
    return metrics


async def promote_model(
    session: AsyncSession,
    settings: Settings,
    *,
    version: str,
) -> ModelVersion:
    model = await _model_by_version(session, version)
    if model is None:
        raise ValueError(f"Unknown model version: {version}")
    active = await session.scalar(select(ModelVersion).where(ModelVersion.active.is_(True)))
    if active and not _improves(model.metrics_json, active.metrics_json, settings):
        raise ValueError("Model does not improve over active baseline enough to promote")
    await session.execute(update(ModelVersion).values(active=False))
    model.active = True
    await session.commit()
    logger.info("model promoted", extra={"version": version})
    return model


def extract_training_features(signal: Signal) -> dict[str, Any]:
    return {field: getattr(signal, field) for field in SIGNAL_TIME_FEATURES}


async def ensure_baseline_model(session: AsyncSession) -> None:
    existing = await _model_by_version(session, "rule_goss_v1")
    if existing:
        return
    session.add(
        ModelVersion(
            version="rule_goss_v1",
            metrics_json={"realized_ev": "0", "win_rate": "0", "sample_size": 0},
            parameters_json={"scorer": "rule_based_goss", "features": list(SIGNAL_TIME_FEATURES)},
            active=True,
        )
    )
    await session.commit()


async def _model_by_version(session: AsyncSession, version: str) -> ModelVersion | None:
    return await session.scalar(select(ModelVersion).where(ModelVersion.version == version))


async def _labeled_rows(
    session: AsyncSession,
    start_date: date | None,
    end_date: date | None,
) -> list[tuple[Signal, SignalResult]]:
    stmt = select(Signal, SignalResult).join(SignalResult, SignalResult.signal_id == Signal.id)
    if start_date:
        stmt = stmt.where(Signal.created_at >= datetime.combine(start_date, time.min, tzinfo=UTC))
    if end_date:
        stmt = stmt.where(Signal.created_at <= datetime.combine(end_date, time.max, tzinfo=UTC))
    return list((await session.execute(stmt)).all())


def _metrics(rows: list[tuple[Signal, SignalResult]]) -> dict[str, Any]:
    wins = len([row for row in rows if row[1].outcome == SignalOutcome.WIN.value])
    losses = len([row for row in rows if row[1].outcome == SignalOutcome.LOSS.value])
    breakevens = len([row for row in rows if row[1].outcome == SignalOutcome.BREAKEVEN.value])
    resolved = wins + losses + breakevens
    r_values = [result.r_multiple or Decimal("0") for _signal, result in rows]
    expected = [signal.expected_value_r for signal, _result in rows]
    realized_ev = sum(r_values, Decimal("0")) / Decimal(len(r_values)) if r_values else Decimal("0")
    expected_ev = sum(expected, Decimal("0")) / Decimal(len(expected)) if expected else Decimal("0")
    return {
        "sample_size": len(rows),
        "wins": wins,
        "losses": losses,
        "breakevens": breakevens,
        "win_rate": str(Decimal(wins) / Decimal(resolved) if resolved else Decimal("0")),
        "realized_ev": str(realized_ev),
        "expected_ev": str(expected_ev),
        "expected_vs_realized_gap": str(expected_ev - realized_ev),
    }


def _improves(candidate: dict[str, Any], active: dict[str, Any], settings: Settings) -> bool:
    candidate_ev = Decimal(str(candidate.get("realized_ev", "0")))
    active_ev = Decimal(str(active.get("realized_ev", "0")))
    return candidate_ev >= active_ev + Decimal(str(settings.model_min_improvement_threshold))
