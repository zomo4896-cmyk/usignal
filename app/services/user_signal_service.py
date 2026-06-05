from abc import ABC, abstractmethod
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Signal, SignalDeliveryLog, Trade, TradingAccount, User
from app.services.access import get_or_create_access_settings
from app.services.account_service import calculate_margin_used
from app.services.settings import get_admin_setting
from app.services.users import (
    increment_daily_signal_count,
    is_user_active,
    reset_daily_signal_count_if_new_day,
)

ACTIVE_TRADE_STATUSES = {"pending", "active", "tp1_hit", "tp2_hit"}


class SignalProvider(ABC):
    @abstractmethod
    async def get_signal_for_account(
        self, session: AsyncSession, account: TradingAccount
    ) -> Signal | None:
        raise NotImplementedError


class ExistingSignalProvider(SignalProvider):
    async def get_signal_for_account(
        self, session: AsyncSession, account: TradingAccount
    ) -> Signal | None:
        manual = await _latest_manual_signal(session)
        if manual and await validate_signal_against_account(session, manual, account):
            return manual
        result = await session.scalars(
            select(Signal)
            .where(Signal.status.in_(["NEW", "SENT"]))
            .where(Signal.strategy != "manual-admin-signal")
            .order_by(Signal.created_at.desc())
            .limit(20)
        )
        for signal in result.all():
            if await validate_signal_against_account(session, signal, account):
                return signal
        return None


async def create_manual_signal(
    session: AsyncSession,
    *,
    symbol: str,
    side: str,
    entry_price: Decimal,
    stop_loss: Decimal,
    tp1: Decimal,
    tp2: Decimal,
    tp3: Decimal,
    suggested_leverage: int,
    risk_percentage: Decimal,
    expires_at: datetime,
    created_by_admin_id: int | None,
) -> Signal:
    direction = side.upper()
    if direction not in {"LONG", "SHORT"}:
        raise ValueError("Side must be LONG or SHORT.")
    risk_per_unit = abs(entry_price - stop_loss)
    if risk_per_unit <= 0:
        raise ValueError("Stop loss must be away from entry.")
    signal = Signal(
        symbol=symbol.upper(),
        timeframe="manual",
        strategy="manual-admin-signal",
        direction=direction,
        entry_price=entry_price,
        stop_loss=stop_loss,
        take_profit_1=tp1,
        take_profit_2=tp2,
        take_profit_3=tp3,
        invalidation_price=stop_loss,
        risk_per_unit=risk_per_unit,
        reward_1_per_unit=abs(tp1 - entry_price),
        reward_2_per_unit=abs(tp2 - entry_price),
        reward_3_per_unit=abs(tp3 - entry_price),
        risk_reward_1=abs(tp1 - entry_price) / risk_per_unit,
        risk_reward_2=abs(tp2 - entry_price) / risk_per_unit,
        risk_reward_3=abs(tp3 - entry_price) / risk_per_unit,
        suggested_risk_pct=risk_percentage,
        max_risk_pct=risk_percentage,
        confidence_score=70,
        confidence_label="MANUAL",
        game_optimal_score=70,
        game_optimal_label="MANUAL",
        expected_value_r=Decimal("0.01"),
        edge_estimate=Decimal("0.01"),
        estimated_win_probability=Decimal("0.50"),
        payoff_ratio=Decimal("1"),
        kelly_fraction=Decimal("0"),
        fractional_kelly=Decimal("0"),
        regret_score=Decimal("0"),
        ruin_risk_score=Decimal("0"),
        volatility_penalty=Decimal("0"),
        liquidity_score=Decimal("70"),
        confluence_score=Decimal("70"),
        regime_score=Decimal("70"),
        payload={
            "source": "manual",
            "expires_at": expires_at.isoformat(),
            "suggested_leverage": suggested_leverage,
            "created_by_admin_id": created_by_admin_id,
        },
        indicators={},
        scoring_breakdown={},
        candle_open_time=datetime.now(UTC),
        status="NEW",
    )
    session.add(signal)
    await session.flush()
    return signal


async def _latest_manual_signal(session: AsyncSession) -> Signal | None:
    result = await session.scalars(
        select(Signal)
        .where(Signal.status.in_(["NEW", "SENT"]))
        .where(Signal.strategy == "manual-admin-signal")
        .order_by(Signal.created_at.desc())
        .limit(20)
    )
    now = datetime.now(UTC)
    for signal in result.all():
        expires_at_raw = (signal.payload or {}).get("expires_at")
        if not expires_at_raw:
            return signal
        try:
            expires_at = datetime.fromisoformat(str(expires_at_raw))
        except ValueError:
            continue
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at > now:
            return signal
    return None


class MockSignalProvider(SignalProvider):
    async def get_signal_for_account(
        self, session: AsyncSession, account: TradingAccount
    ) -> Signal | None:
        signal = Signal(
            symbol="BTCUSDT",
            timeframe="15m",
            strategy="mock-dev-signal",
            direction="LONG",
            entry_price=Decimal("65000"),
            stop_loss=Decimal("64300"),
            take_profit_1=Decimal("65800"),
            take_profit_2=Decimal("66400"),
            take_profit_3=Decimal("67200"),
            invalidation_price=Decimal("64300"),
            risk_per_unit=Decimal("700"),
            reward_1_per_unit=Decimal("800"),
            reward_2_per_unit=Decimal("1400"),
            reward_3_per_unit=Decimal("2200"),
            risk_reward_1=Decimal("1.14"),
            risk_reward_2=Decimal("2.00"),
            risk_reward_3=Decimal("3.14"),
            suggested_risk_pct=Decimal("0.50"),
            max_risk_pct=Decimal("1.00"),
            confidence_score=75,
            confidence_label="HIGH",
            game_optimal_score=70,
            game_optimal_label="VALID",
            expected_value_r=Decimal("0.35"),
            edge_estimate=Decimal("0.35"),
            estimated_win_probability=Decimal("0.56"),
            payoff_ratio=Decimal("2.0"),
            kelly_fraction=Decimal("0.02"),
            fractional_kelly=Decimal("0.005"),
            regret_score=Decimal("20"),
            ruin_risk_score=Decimal("5"),
            volatility_penalty=Decimal("3"),
            liquidity_score=Decimal("80"),
            confluence_score=Decimal("75"),
            regime_score=Decimal("72"),
            payload={"mock": True},
            indicators={},
            scoring_breakdown={},
            candle_open_time=datetime.now(UTC),
            status="NEW",
        )
        session.add(signal)
        await session.flush()
        return signal


async def get_signal_for_account(
    session: AsyncSession,
    *,
    user: User,
    account: TradingAccount,
    provider: SignalProvider,
) -> Signal | None:
    await validate_signal_request(session, user=user, account=account)
    signal = await provider.get_signal_for_account(session, account)
    if signal is None:
        return None
    await log_signal_delivery(session, user=user, account=account, signal=signal, status="offered")
    await increment_daily_signal_count(session, user)
    return signal


async def validate_signal_request(
    session: AsyncSession, *, user: User, account: TradingAccount
) -> None:
    if not is_user_active(user):
        raise ValueError("User is not active.")
    if account.status != "active":
        raise ValueError("Account is not active.")
    access = await get_or_create_access_settings(session, user.id)
    if not access.signal_access:
        raise ValueError("Signal access is disabled for this user.")
    if account.balance_update_required:
        raise ValueError(
            "Please update your current account balance before requesting another signal."
        )
    if (await get_admin_setting(session, "maintenance_mode")).get("enabled"):
        raise ValueError("Bot is in maintenance mode.")
    if not (await get_admin_setting(session, "signal_delivery")).get("enabled", True):
        raise ValueError("Signal delivery is disabled.")
    limits = await get_admin_setting(session, "signal_limits")
    risk_limits = await get_admin_setting(session, "risk_limits")
    await reset_daily_signal_count_if_new_day(session, user)
    daily_limit = int(limits.get("daily_signal_limit") or 0)
    if daily_limit and user.daily_signal_count >= daily_limit:
        raise ValueError("Daily signal limit reached.")
    cooldown_minutes = int(limits.get("signal_cooldown_minutes") or 0)
    if cooldown_minutes:
        latest_delivery = await session.scalar(
            select(SignalDeliveryLog)
            .where(
                SignalDeliveryLog.user_id == user.id,
                SignalDeliveryLog.account_id == account.id,
                SignalDeliveryLog.status.in_(["offered", "followed"]),
                SignalDeliveryLog.created_at
                >= datetime.now(UTC) - timedelta(minutes=cooldown_minutes),
            )
            .order_by(SignalDeliveryLog.created_at.desc())
            .limit(1)
        )
        if latest_delivery is not None:
            raise ValueError("Signal cooldown is still active for this account.")
    active_account_trades = await count_active_trades(session, account_id=account.id)
    if limits.get("one_active_trade_per_account", True) and active_account_trades:
        raise ValueError("This account already has an active trade.")
    max_account_trades = int(risk_limits.get("max_active_trades_per_account") or 0)
    if max_account_trades and active_account_trades >= max_account_trades:
        raise ValueError("Account active trade limit reached.")
    max_user_trades = int(risk_limits.get("max_active_trades_per_user") or 0)
    if max_user_trades and await count_active_trades(session, user_id=user.id) >= max_user_trades:
        raise ValueError("User active trade limit reached.")


async def validate_signal_against_account(
    session: AsyncSession, signal: Signal, account: TradingAccount
) -> bool:
    del session
    if signal.entry_price is None or signal.stop_loss is None or signal.take_profit_1 is None:
        return False
    return account.max_trade_amount_after_leverage <= account.current_balance * Decimal(
        account.leverage
    )


async def calculate_position_size(account: TradingAccount) -> tuple[Decimal, Decimal]:
    margin_used = calculate_margin_used(
        account.max_trade_amount_after_leverage, account.leverage
    )
    return account.max_trade_amount_after_leverage, margin_used


async def log_signal_delivery(
    session: AsyncSession,
    *,
    user: User,
    account: TradingAccount,
    signal: Signal,
    status: str,
) -> SignalDeliveryLog:
    delivery = SignalDeliveryLog(
        user_id=user.id,
        account_id=account.id,
        signal_id=signal.id,
        status=status,
        metadata_={"symbol": signal.symbol, "side": signal.direction},
    )
    session.add(delivery)
    await session.flush()
    return delivery


async def count_active_trades(
    session: AsyncSession, *, user_id: int | None = None, account_id: int | None = None
) -> int:
    stmt = select(func.count()).select_from(Trade).where(Trade.status.in_(ACTIVE_TRADE_STATUSES))
    if user_id is not None:
        stmt = stmt.where(Trade.user_id == user_id)
    if account_id is not None:
        stmt = stmt.where(Trade.account_id == account_id)
    return int(await session.scalar(stmt) or 0)
