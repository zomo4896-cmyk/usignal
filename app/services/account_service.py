import re
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import BalanceHistory, TradingAccount, User
from app.services.settings import get_admin_setting
from app.utils.time import utc_now

ACCOUNT_NAME_RE = re.compile(r"^[A-Za-z0-9 _-]{2,30}$")


def parse_positive_decimal(value: str, field_name: str) -> Decimal:
    try:
        numeric = Decimal(value.strip().replace(",", ""))
    except (InvalidOperation, AttributeError):
        raise ValueError(f"{field_name} must be numeric.") from None
    if numeric <= 0:
        raise ValueError(f"{field_name} must be greater than 0.")
    return numeric


def parse_positive_int(value: str, field_name: str) -> int:
    cleaned = value.strip().lower().removesuffix("x")
    if not cleaned.isdigit():
        raise ValueError(f"{field_name} must be an integer.")
    numeric = int(cleaned)
    if numeric <= 0:
        raise ValueError(f"{field_name} must be greater than 0.")
    return numeric


async def validate_account_settings(
    session: AsyncSession,
    *,
    user_id: int,
    account_name: str,
    current_balance: Decimal,
    leverage: int,
    max_trade_amount_after_leverage: Decimal,
    existing_account_id: int | None = None,
) -> None:
    cleaned_name = account_name.strip()
    if not ACCOUNT_NAME_RE.match(cleaned_name):
        raise ValueError(
            "Account name must be 2 to 30 characters and use letters, numbers, "
            "spaces, dash, or underscore."
        )
    stmt = select(TradingAccount).where(
        TradingAccount.user_id == user_id,
        TradingAccount.account_name == cleaned_name,
        TradingAccount.status != "deleted",
    )
    existing = await session.scalar(stmt)
    if existing and existing.id != existing_account_id:
        raise ValueError("Account name must be unique.")
    settings = await _risk_limits(session)
    min_leverage = int(settings.get("min_leverage") or 1)
    max_leverage = int(settings.get("max_leverage") or 100)
    if leverage < min_leverage or leverage > max_leverage:
        raise ValueError(f"Leverage must be between {min_leverage}x and {max_leverage}x.")
    if max_trade_amount_after_leverage > current_balance * Decimal(leverage):
        raise ValueError("Max trade amount cannot exceed balance multiplied by leverage.")
    max_exposure = settings.get("max_trade_amount_after_leverage")
    if max_exposure is not None and max_trade_amount_after_leverage > Decimal(str(max_exposure)):
        raise ValueError("Max trade amount exceeds admin risk limits.")
    max_margin_percent = Decimal(str(settings.get("max_margin_percent") or 100))
    margin_used = calculate_margin_used(max_trade_amount_after_leverage, leverage)
    if margin_used > current_balance * max_margin_percent / Decimal("100"):
        raise ValueError("Margin used exceeds admin max margin percentage.")
    min_balance = Decimal(str(settings.get("min_account_balance") or 1))
    if current_balance < min_balance:
        raise ValueError("Account balance is below the admin minimum.")


async def create_account(
    session: AsyncSession,
    *,
    user: User,
    account_name: str,
    current_balance: Decimal,
    leverage: int,
    max_trade_amount_after_leverage: Decimal,
    exchange_name: str | None = None,
) -> TradingAccount:
    cleaned_name = account_name.strip()
    await validate_account_settings(
        session,
        user_id=user.id,
        account_name=cleaned_name,
        current_balance=current_balance,
        leverage=leverage,
        max_trade_amount_after_leverage=max_trade_amount_after_leverage,
    )
    account = TradingAccount(
        user_id=user.id,
        account_name=cleaned_name,
        exchange_name=exchange_name,
        current_balance=current_balance,
        leverage=leverage,
        max_trade_amount_after_leverage=max_trade_amount_after_leverage,
        balance_updated_at=utc_now(),
    )
    session.add(account)
    await session.flush()
    return account


async def update_account(
    session: AsyncSession,
    *,
    account: TradingAccount,
    account_name: str | None = None,
    current_balance: Decimal | None = None,
    leverage: int | None = None,
    max_trade_amount_after_leverage: Decimal | None = None,
) -> TradingAccount:
    next_name = account_name.strip() if account_name is not None else account.account_name
    next_balance = current_balance if current_balance is not None else account.current_balance
    next_leverage = leverage if leverage is not None else account.leverage
    next_exposure = (
        max_trade_amount_after_leverage
        if max_trade_amount_after_leverage is not None
        else account.max_trade_amount_after_leverage
    )
    await validate_account_settings(
        session,
        user_id=account.user_id,
        account_name=next_name,
        current_balance=next_balance,
        leverage=next_leverage,
        max_trade_amount_after_leverage=next_exposure,
        existing_account_id=account.id,
    )
    account.account_name = next_name
    account.current_balance = next_balance
    account.leverage = next_leverage
    account.max_trade_amount_after_leverage = next_exposure
    await session.flush()
    return account


async def delete_account(session: AsyncSession, account: TradingAccount) -> None:
    account.status = "deleted"
    await session.flush()


async def get_account(
    session: AsyncSession, *, user_id: int, account_id: int
) -> TradingAccount | None:
    return await session.scalar(
        select(TradingAccount).where(
            TradingAccount.id == account_id,
            TradingAccount.user_id == user_id,
            TradingAccount.status != "deleted",
        )
    )


async def list_user_accounts(session: AsyncSession, user_id: int) -> list[TradingAccount]:
    result = await session.scalars(
        select(TradingAccount)
        .where(TradingAccount.user_id == user_id, TradingAccount.status != "deleted")
        .order_by(TradingAccount.created_at.asc())
    )
    return list(result.all())


async def update_balance(
    session: AsyncSession,
    *,
    account: TradingAccount,
    new_balance: Decimal,
    reason: str = "manual_update",
    related_trade_id: int | None = None,
) -> BalanceHistory:
    if new_balance <= 0:
        raise ValueError("Balance must be greater than 0.")
    old_balance = account.current_balance
    account.current_balance = new_balance
    account.balance_updated_at = utc_now()
    account.balance_update_required = False
    history = BalanceHistory(
        user_id=account.user_id,
        account_id=account.id,
        old_balance=old_balance,
        new_balance=new_balance,
        reason=reason,
        related_trade_id=related_trade_id,
    )
    session.add(history)
    await session.flush()
    return history


async def recent_balance_history(
    session: AsyncSession, account_id: int, limit: int = 5
) -> list[BalanceHistory]:
    result = await session.scalars(
        select(BalanceHistory)
        .where(BalanceHistory.account_id == account_id)
        .order_by(BalanceHistory.created_at.desc())
        .limit(limit)
    )
    return list(result.all())


def calculate_margin_used(max_trade_amount_after_leverage: Decimal, leverage: int) -> Decimal:
    return max_trade_amount_after_leverage / Decimal(leverage)


async def _risk_limits(session: AsyncSession) -> dict[str, object]:
    return await get_admin_setting(session, "risk_limits")
