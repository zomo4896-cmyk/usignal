from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.indicators.models import IndicatorSet


@dataclass(frozen=True)
class MarketContext:
    liquidity_score: Decimal
    regime_score: Decimal
    higher_timeframe_confirmation: Decimal = Decimal("50")


@dataclass(frozen=True)
class RiskModelResult:
    entry_price: Decimal
    stop_loss: Decimal
    take_profit_1: Decimal
    take_profit_2: Decimal
    take_profit_3: Decimal
    invalidation_price: Decimal
    risk_per_unit: Decimal
    reward_1_per_unit: Decimal
    reward_2_per_unit: Decimal
    reward_3_per_unit: Decimal
    risk_reward_1: Decimal
    risk_reward_2: Decimal
    risk_reward_3: Decimal
    suggested_risk_pct: Decimal
    max_risk_pct: Decimal
    position_size_guidance: str


@dataclass(frozen=True)
class ScoreResult:
    confidence_score: int
    confidence_label: str
    game_optimal_score: int
    game_optimal_label: str
    expected_value_r: Decimal
    edge_estimate: Decimal
    estimated_win_probability: Decimal
    payoff_ratio: Decimal
    kelly_fraction: Decimal
    fractional_kelly: Decimal
    regret_score: Decimal
    ruin_risk_score: Decimal
    volatility_penalty: Decimal
    liquidity_score: Decimal
    confluence_score: Decimal
    regime_score: Decimal
    breakdown: dict[str, str | int]


@dataclass(frozen=True)
class SignalCandidate:
    symbol: str
    timeframe: str
    strategy: str
    direction: str
    candle_open_time: datetime
    indicators: IndicatorSet
    risk: RiskModelResult
    score: ScoreResult

    def payload(self) -> dict[str, str | int]:
        return {
            "position_size_guidance": self.risk.position_size_guidance,
            "confidence_score": self.score.confidence_score,
            "game_optimal_score": self.score.game_optimal_score,
            "expected_value_r": str(self.score.expected_value_r),
            "model_version": "rule_goss_v1",
        }
