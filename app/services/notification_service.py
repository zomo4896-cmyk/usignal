from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Signal, Trade, TradingAccount
from app.services.account_service import calculate_margin_used
from app.services.settings import get_admin_setting
from app.utils.html import html_escape

DEFAULT_DISCLAIMER = (
    "Trading involves risk. Signals are informational only and do not guarantee profit. "
    "You are responsible for your own trades and balance updates."
)
DISCLAIMER = DEFAULT_DISCLAIMER


async def get_disclaimer_text(session: AsyncSession) -> str:
    setting = await get_admin_setting(session, "disclaimer")
    return str(setting.get("text") or DEFAULT_DISCLAIMER)


async def get_support_text(session: AsyncSession) -> str:
    setting = await get_admin_setting(session, "support")
    return str(
        setting.get("contact_text")
        or "Contact support if you need help with access or account setup."
    )


async def format_main_menu_text(session: AsyncSession) -> str:
    support = await get_support_text(session)
    return f"Welcome back.\nChoose an option below.\n\n{html_escape(support)}"


async def format_access_request_text(session: AsyncSession) -> str:
    support = await get_support_text(session)
    return (
        "Your access request has been sent. Please wait for admin approval.\n\n"
        f"{html_escape(support)}"
    )


def format_account_review(
    *, account_name: str, balance: Decimal, leverage: int, max_trade_amount: Decimal
) -> str:
    margin = calculate_margin_used(max_trade_amount, leverage)
    return (
        "<b>Account Setup Review</b>\n\n"
        f"Account name: {html_escape(account_name)}\n"
        f"Balance: {_money(balance)} USDT\n"
        f"Leverage: {leverage}x\n"
        f"Max trade amount after leverage: {_money(max_trade_amount)} USDT\n"
        f"Estimated margin needed: {_money(margin)} USDT"
    )


def format_account_detail(account: TradingAccount, open_trades: int = 0) -> str:
    return (
        f"<b>Account:</b> {html_escape(account.account_name)}\n"
        f"Current balance: {_money(account.current_balance)} USDT\n"
        f"Leverage: {account.leverage}x\n"
        "Max trade amount after leverage: "
        f"{_money(account.max_trade_amount_after_leverage)} USDT\n"
        f"Status: {html_escape(account.status.title())}\n"
        f"Open trades: {open_trades}"
    )


async def format_signal_offer(
    session: AsyncSession, signal: Signal, account: TradingAccount
) -> str:
    margin = calculate_margin_used(account.max_trade_amount_after_leverage, account.leverage)
    mock_note = "\n\n<i>Development mock signal.</i>" if (signal.payload or {}).get("mock") else ""
    disclaimer = await get_disclaimer_text(session)
    return (
        f"<b>Signal for {html_escape(account.account_name)}</b>\n\n"
        f"Pair: <code>{html_escape(signal.symbol)}</code>\n"
        f"Direction: <b>{html_escape(signal.direction)}</b>\n"
        f"Entry: <code>{_money(signal.entry_price)}</code>\n"
        f"Stop Loss: <code>{_money(signal.stop_loss)}</code>\n"
        f"TP1: <code>{_money(signal.take_profit_1)}</code>\n"
        f"TP2: <code>{_money(signal.take_profit_2)}</code>\n"
        f"TP3: <code>{_money(signal.take_profit_3 or signal.take_profit_2)}</code>\n\n"
        "<b>Account settings:</b>\n"
        f"Balance: {_money(account.current_balance)} USDT\n"
        f"Leverage: {account.leverage}x\n"
        "Max trade amount after leverage: "
        f"{_money(account.max_trade_amount_after_leverage)} USDT\n"
        f"Estimated margin used: {_money(margin)} USDT"
        f"{mock_note}\n\n"
        f"<i>{html_escape(disclaimer)}</i>"
    )


def format_trade_detail(trade: Trade) -> str:
    return (
        f"<b>Active Trade #{trade.id}</b>\n\n"
        f"Pair: <code>{html_escape(trade.symbol)}</code>\n"
        f"Direction: <b>{html_escape(trade.side)}</b>\n"
        f"Entry: <code>{_money(trade.entry_price)}</code>\n"
        f"Stop Loss: <code>{_money(trade.stop_loss)}</code>\n"
        f"TP1: <code>{_money(trade.tp1)}</code>\n"
        f"TP2: <code>{_money(trade.tp2)}</code>\n"
        f"TP3: <code>{_money(trade.tp3 or trade.tp2)}</code>\n"
        f"Leverage: {trade.leverage}x\n"
        f"Position size: {_money(trade.position_size_after_leverage)} USDT\n"
        f"Margin used: {_money(trade.margin_used)} USDT\n"
        f"Status: {html_escape(trade.status)}"
    )


async def format_tp_sl_alert(
    session: AsyncSession, trade: Trade, account: TradingAccount, latest_price: Decimal
) -> str:
    if trade.status == "sl_hit":
        title = "🛑 Stop Loss Hit"
        level = f"Stop Loss: {_money(trade.stop_loss)}"
    else:
        label = trade.status.upper().replace("_HIT", "")
        title = f"🎯 {label} Hit!"
        level_value = {"TP1": trade.tp1, "TP2": trade.tp2, "TP3": trade.tp3 or trade.tp2}.get(
            label, trade.tp1
        )
        level = f"{label}: {_money(level_value)}"
    support = await get_support_text(session)
    return (
        f"<b>{title}</b>\n\n"
        f"Account: {html_escape(account.account_name)}\n"
        f"Pair: <code>{html_escape(trade.symbol)}</code>\n"
        f"Direction: <b>{html_escape(trade.side)}</b>\n"
        f"Entry: {_money(trade.entry_price)}\n"
        f"{level}\n"
        f"Latest price: {_money(latest_price)}\n\n"
        "Please update your current account balance before requesting the next signal.\n\n"
        f"{html_escape(support)}"
    )


def _money(value: Decimal) -> str:
    return f"{Decimal(str(value)).quantize(Decimal('0.01')):f}"
