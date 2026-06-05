from collections.abc import Sequence

from app.db.models import Trade, TradingAccount


def keyboard(rows: list[list[tuple[str, str]]]) -> dict[str, object]:
    return {
        "inline_keyboard": [
            [{"text": text, "callback_data": callback_data} for text, callback_data in row]
            for row in rows
        ]
    }


def main_menu_keyboard() -> dict[str, object]:
    return keyboard(
        [
            [("➕ Add Account", "user:add_account"), ("📊 My Accounts", "user:accounts")],
            [("⚡ Get New Signal", "user:signal:new"), ("📈 Active Trades", "user:trades")],
            [("💰 Update Balance", "user:balance:choose"), ("❓ Help", "user:help")],
        ]
    )


def access_request_keyboard() -> dict[str, object]:
    return keyboard(
        [
            [("🔄 Check Status", "user:main")],
            [("❓ Help", "user:help")],
        ]
    )


def account_list_keyboard(accounts: Sequence[TradingAccount]) -> dict[str, object]:
    rows = [[(account.account_name, f"user:account:view:{account.id}")] for account in accounts]
    rows.append([("➕ Add Account", "user:add_account")])
    rows.append(nav_row())
    return keyboard(rows)


def account_detail_keyboard(account_id: int) -> dict[str, object]:
    return keyboard(
        [
            [("⚡ Get New Signal", f"user:signal:account:{account_id}")],
            [
                ("💰 Update Balance", f"user:balance:update:{account_id}"),
                ("✏️ Edit Account", f"user:account:edit:{account_id}"),
            ],
            [("🗑 Delete Account", f"user:account:delete:{account_id}")],
            nav_row(),
        ]
    )


def account_choice_keyboard(accounts: Sequence[TradingAccount], prefix: str) -> dict[str, object]:
    rows = [[(account.account_name, f"{prefix}:{account.id}")] for account in accounts]
    rows.append(nav_row())
    return keyboard(rows)


def account_edit_keyboard(account_id: int) -> dict[str, object]:
    return keyboard(
        [
            [("Account Name", f"user:account:editfield:{account_id}:name")],
            [("Current Balance", f"user:account:editfield:{account_id}:balance")],
            [("Leverage", f"user:account:editfield:{account_id}:leverage")],
            [("Max Trade Amount", f"user:account:editfield:{account_id}:max")],
            [("⬅️ Back", f"user:account:view:{account_id}"), ("🏠 Main Menu", "user:main")],
        ]
    )


def account_review_keyboard() -> dict[str, object]:
    return keyboard(
        [
            [("✅ Save Account", "user:account:save")],
            [("✏️ Edit", "user:add_account"), ("❌ Cancel", "user:main")],
        ]
    )


def signal_offer_keyboard(signal_id: int, account_id: int) -> dict[str, object]:
    return keyboard(
        [
            [("✅ Follow Signal", f"user:signal:follow:{signal_id}:{account_id}")],
            [
                ("❌ Skip", f"user:signal:skip:{signal_id}:{account_id}"),
                ("🔄 Get Another Signal", "user:signal:new"),
            ],
            [("🏠 Main Menu", "user:main")],
        ]
    )


def trade_list_keyboard(trades: Sequence[Trade]) -> dict[str, object]:
    rows = [
        [(f"{trade.symbol} {trade.side} ({trade.status})", f"user:trade:view:{trade.id}")]
        for trade in trades
    ]
    rows.append(nav_row())
    return keyboard(rows)


def trade_alert_keyboard(account_id: int, trade_id: int) -> dict[str, object]:
    return keyboard(
        [
            [("💰 Update Balance Now", f"user:balance:update:{account_id}:{trade_id}")],
            [("📈 View Trade", f"user:trade:view:{trade_id}"), ("🏠 Main Menu", "user:main")],
        ]
    )


def cancel_keyboard() -> dict[str, object]:
    return keyboard([[("❌ Cancel", "user:main")]])


def nav_row() -> list[tuple[str, str]]:
    return [("⬅️ Back", "user:main"), ("🏠 Main Menu", "user:main")]
