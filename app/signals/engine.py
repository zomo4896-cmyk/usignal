import logging
from decimal import Decimal

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import Signal, SignalStatus
from app.marketdata.candle_store import get_recent_candles
from app.signals.dedupe import duplicate_status
from app.signals.models import MarketContext, SignalCandidate
from app.signals.quality import QualityDecision, QualityGate
from app.signals.regime import regime_score
from app.signals.strategies import EmaRsiVolumeBreakoutStrategy
from app.telegram.client import TelegramClient
from app.telegram.formatter import format_signal_message
from app.utils.time import utc_now

logger = logging.getLogger(__name__)


class SignalEngine:
    def __init__(
        self,
        settings: Settings,
        strategy: EmaRsiVolumeBreakoutStrategy,
        telegram: TelegramClient,
    ) -> None:
        self._settings = settings
        self._strategy = strategy
        self._telegram = telegram
        self._quality_gate = QualityGate(settings)

    async def evaluate_symbol_timeframe(
        self, session: AsyncSession, symbol: str, timeframe: str, liquidity_score: float = 60
    ) -> SignalCandidate | None:
        candles = list(await get_recent_candles(session, symbol, timeframe, 160))
        if len(candles) < self._strategy.required_candles:
            return None
        from app.indicators.calculations import build_indicators

        indicators = build_indicators(candles)
        if indicators is None:
            return None
        context = MarketContext(
            liquidity_score=_dec(liquidity_score),
            regime_score=regime_score(indicators),
        )
        candidate = self._strategy.evaluate(symbol, timeframe, candles, context)
        if candidate is None:
            return None
        base_status = await self._suppression_status(session, candidate)
        decision = await self._quality_gate.evaluate(session, candidate, base_status)
        signal_id = await self._insert_signal(session, candidate, decision.status, decision)
        logger.info(
            "candidate signal generated",
            extra={
                "signal_id": signal_id,
                "symbol": candidate.symbol,
                "timeframe": candidate.timeframe,
                "direction": candidate.direction,
                "status": decision.status,
                "quality_score": str(decision.quality_score),
                "model_version": self._settings.active_model_version,
            },
        )
        if not decision.passed:
            await session.commit()
            logger.info(
                "signal rejected",
                extra={
                    "signal_id": signal_id,
                    "symbol": candidate.symbol,
                    "reason": decision.rejection_reason,
                },
            )
            return candidate
        try:
            message_id = await self._telegram.send_message(format_signal_message(candidate))
            await self._mark_sent(session, signal_id, message_id)
            logger.info(
                "signal published",
                extra={"signal_id": signal_id, "symbol": candidate.symbol},
            )
        except Exception as exc:
            await self._mark_error(session, signal_id, str(exc))
            raise
        return candidate

    async def _suppression_status(self, session: AsyncSession, candidate: SignalCandidate) -> str:
        if (
            candidate.score.confidence_score < self._settings.min_confidence_score
            or candidate.score.game_optimal_score < self._settings.min_game_optimal_score
            or candidate.score.expected_value_r <= 0
            or candidate.risk.risk_reward_2 < _dec(self._settings.min_risk_reward_2)
            or candidate.score.fractional_kelly <= 0
            or candidate.score.regime_score < _dec(self._settings.min_regime_score)
        ):
            return SignalStatus.SUPPRESSED_LOW_SCORE.value
        if self._settings.liquidity_filter_enabled and candidate.score.liquidity_score < _dec(
            self._settings.min_liquidity_score
        ):
            return SignalStatus.SUPPRESSED_LOW_LIQUIDITY.value
        duplicate = await duplicate_status(
            session,
            candidate.symbol,
            candidate.timeframe,
            candidate.strategy,
            candidate.direction,
            self._settings.signal_cooldown_minutes,
            self._settings.min_goss_improvement_for_repeat,
            self._settings.min_price_move_atr_multiple,
            candidate.score.game_optimal_score,
            candidate.risk.entry_price,
            candidate.indicators.atr14,
        )
        return duplicate or SignalStatus.NEW.value

    async def _insert_signal(
        self,
        session: AsyncSession,
        c: SignalCandidate,
        status: str,
        decision: QualityDecision,
    ) -> int:
        values = {
            "symbol": c.symbol,
            "timeframe": c.timeframe,
            "strategy": c.strategy,
            "direction": c.direction,
            "entry_price": c.risk.entry_price,
            "stop_loss": c.risk.stop_loss,
            "take_profit_1": c.risk.take_profit_1,
            "take_profit_2": c.risk.take_profit_2,
            "take_profit_3": c.risk.take_profit_3,
            "invalidation_price": c.risk.invalidation_price,
            "risk_per_unit": c.risk.risk_per_unit,
            "reward_1_per_unit": c.risk.reward_1_per_unit,
            "reward_2_per_unit": c.risk.reward_2_per_unit,
            "reward_3_per_unit": c.risk.reward_3_per_unit,
            "risk_reward_1": c.risk.risk_reward_1,
            "risk_reward_2": c.risk.risk_reward_2,
            "risk_reward_3": c.risk.risk_reward_3,
            "suggested_risk_pct": c.risk.suggested_risk_pct,
            "max_risk_pct": c.risk.max_risk_pct,
            "confidence_score": c.score.confidence_score,
            "confidence_label": c.score.confidence_label,
            "game_optimal_score": c.score.game_optimal_score,
            "game_optimal_label": c.score.game_optimal_label,
            "expected_value_r": c.score.expected_value_r,
            "edge_estimate": c.score.edge_estimate,
            "estimated_win_probability": c.score.estimated_win_probability,
            "payoff_ratio": c.score.payoff_ratio,
            "kelly_fraction": c.score.kelly_fraction,
            "fractional_kelly": c.score.fractional_kelly,
            "regret_score": c.score.regret_score,
            "ruin_risk_score": c.score.ruin_risk_score,
            "volatility_penalty": c.score.volatility_penalty,
            "liquidity_score": c.score.liquidity_score,
            "confluence_score": c.score.confluence_score,
            "regime_score": c.score.regime_score,
            "quality_score": decision.quality_score,
            "min_quality_score": decision.min_quality_score,
            "model_version": self._settings.active_model_version,
            "rejection_reason": decision.rejection_reason,
            "payload": c.payload(),
            "indicators": c.indicators.as_payload(),
            "scoring_breakdown": c.score.breakdown,
            "candle_open_time": c.candle_open_time,
            "status": status,
            "expires_at": decision.expires_at,
        }
        stmt = (
            insert(Signal)
            .values(**values)
            .on_conflict_do_nothing(constraint="uq_signals_candle")
            .returning(Signal.id)
        )
        signal_id = await session.scalar(stmt)
        await session.commit()
        return int(signal_id or 0)

    async def _mark_sent(
        self, session: AsyncSession, signal_id: int, message_id: int | None
    ) -> None:
        signal = await session.get(Signal, signal_id) if signal_id else None
        if signal:
            signal.status = SignalStatus.SENT.value
            signal.telegram_message_id = str(message_id) if message_id is not None else None
            signal.sent_at = utc_now()
            await session.commit()

    async def _mark_error(self, session: AsyncSession, signal_id: int, error: str) -> None:
        signal = await session.get(Signal, signal_id) if signal_id else None
        if signal:
            signal.status = SignalStatus.ERROR.value
            signal.error_message = error[:2000]
            await session.commit()


def _dec(value: float | int) -> Decimal:
    return Decimal(str(value))
