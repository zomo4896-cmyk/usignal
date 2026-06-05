from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import Signal, SignalStatus
from app.signals.models import SignalCandidate


@dataclass(frozen=True)
class QualityDecision:
    passed: bool
    status: str
    quality_score: Decimal
    min_quality_score: Decimal
    rejection_reason: str | None
    expires_at: datetime


class QualityGate:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def evaluate(
        self,
        session: AsyncSession,
        candidate: SignalCandidate,
        base_status: str | None = None,
    ) -> QualityDecision:
        reasons: list[str] = []
        quality_score = Decimal(candidate.score.game_optimal_score)
        min_quality_score = _dec(self._settings.min_quality_score)

        if base_status and base_status != SignalStatus.NEW.value:
            reasons.append(_status_reason(base_status))
        if candidate.score.confidence_score < self._settings.min_confidence_score:
            reasons.append(f"confidence<{self._settings.min_confidence_score}")
        if candidate.score.game_optimal_score < self._settings.min_game_optimal_score:
            reasons.append(f"goss<{self._settings.min_game_optimal_score}")
        if quality_score < min_quality_score:
            reasons.append(f"quality<{min_quality_score}")
        if candidate.score.expected_value_r < _dec(self._settings.min_expected_value):
            reasons.append(f"ev<{self._settings.min_expected_value}")
        if candidate.score.estimated_win_probability < _dec(self._settings.min_probability_win):
            reasons.append(f"probability<{self._settings.min_probability_win}")
        if candidate.risk.risk_reward_2 < _dec(self._settings.min_risk_reward_2):
            reasons.append(f"rr2<{self._settings.min_risk_reward_2}")
        if candidate.score.fractional_kelly <= 0:
            reasons.append("fractional_kelly<=0")
        if candidate.score.regime_score < _dec(self._settings.min_regime_score):
            reasons.append(f"regime<{self._settings.min_regime_score}")
        if self._settings.liquidity_filter_enabled and candidate.score.liquidity_score < _dec(
            self._settings.min_liquidity_score
        ):
            reasons.append(f"liquidity<{self._settings.min_liquidity_score}")
        if await self._daily_signal_count(session) >= self._settings.max_daily_signals:
            reasons.append(f"daily_limit>={self._settings.max_daily_signals}")
        open_count = await self._open_symbol_count(session, candidate.symbol)
        if open_count >= self._settings.max_open_signals_per_symbol:
            reasons.append(f"open_symbol_limit>={self._settings.max_open_signals_per_symbol}")

        expires_at = candidate.candle_open_time + timedelta(
            minutes=self._settings.signal_expiry_minutes
        )
        if reasons:
            status = _rejected_status(base_status, reasons)
            return QualityDecision(
                passed=False,
                status=status,
                quality_score=quality_score,
                min_quality_score=min_quality_score,
                rejection_reason="; ".join(reasons),
                expires_at=expires_at,
            )
        return QualityDecision(
            passed=True,
            status=SignalStatus.NEW.value,
            quality_score=quality_score,
            min_quality_score=min_quality_score,
            rejection_reason=None,
            expires_at=expires_at,
        )

    async def _daily_signal_count(self, session: AsyncSession) -> int:
        start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        stmt = select(func.count(Signal.id)).where(
            Signal.created_at >= start,
            Signal.status.in_([SignalStatus.SENT.value, SignalStatus.OPEN.value]),
        )
        return int(await session.scalar(stmt) or 0)

    async def _open_symbol_count(self, session: AsyncSession, symbol: str) -> int:
        stmt = select(func.count(Signal.id)).where(
            Signal.symbol == symbol.upper(),
            Signal.status.in_([SignalStatus.SENT.value, SignalStatus.OPEN.value]),
        )
        return int(await session.scalar(stmt) or 0)


def _dec(value: float | int | str) -> Decimal:
    return Decimal(str(value))


def _status_reason(status: str) -> str:
    return status.lower()


def _rejected_status(base_status: str | None, reasons: list[str]) -> str:
    if base_status in {
        SignalStatus.SUPPRESSED_DUPLICATE.value,
        SignalStatus.SUPPRESSED_LOW_SCORE.value,
        SignalStatus.SUPPRESSED_LOW_LIQUIDITY.value,
    }:
        return base_status
    if any(reason.startswith("liquidity<") for reason in reasons):
        return SignalStatus.SUPPRESSED_LOW_LIQUIDITY.value
    if reasons:
        return SignalStatus.SUPPRESSED_LOW_SCORE.value
    return SignalStatus.REJECTED.value
