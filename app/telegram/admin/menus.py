from collections.abc import Sequence

from app.db.models import User, UserAccessSettings, UserRiskSettings
from app.services.access import ACCESS_MODULES


def keyboard(rows: list[list[tuple[str, str]]]) -> dict[str, object]:
    return {
        "inline_keyboard": [
            [{"text": text, "callback_data": callback_data} for text, callback_data in row]
            for row in rows
        ]
    }


def admin_home_keyboard() -> dict[str, object]:
    return keyboard(
        [
            [("👥 Members", "adm:users"), ("✅ Access Requests", "adm:pending")],
            [("➕ Add User", "adm:add"), ("🔍 Find User", "adm:find")],
            [("⚙️ Signal Settings", "adm:sigsettings"), ("🛡 Risk Limits", "adm:risklimits")],
            [("📢 Broadcast", "adm:broadcast"), ("📜 Logs", "adm:logs")],
            [("🔧 Bot Settings", "adm:botsettings"), ("📊 System Status", "adm:status")],
        ]
    )


def home_nav() -> list[tuple[str, str]]:
    return [("⬅️ Back", "adm:home"), ("🏠 Admin Home", "adm:home")]


def user_actions_keyboard(user: User) -> dict[str, object]:
    rows = [
        [("✅ Approve", f"adm:u:ap:{user.id}"), ("⚙️ Configure", f"adm:u:cfg:{user.id}")],
        [("📊 Accounts", f"adm:u:accounts:{user.id}"), ("📈 Trades", f"adm:u:trades:{user.id}")],
        [("💰 Balance History", f"adm:u:balances:{user.id}")],
        [
            ("🧑‍💼 Assign Partner", f"adm:partner:{user.id}"),
            ("📝 Add Note", f"adm:note:{user.id}"),
        ],
        [
            ("🔄 Reset Usage", f"adm:u:resetusage:{user.id}"),
            ("⏳ Set Expiry", f"adm:u:expiry:{user.id}"),
        ],
    ]
    if user.status in {"suspended", "blocked", "paused"}:
        rows.append([("✅ Reactivate", f"adm:u:un:{user.id}")])
    else:
        rows.append([("⏸ Pause", f"adm:u:pause:{user.id}"), ("🚫 Block", f"adm:u:block:{user.id}")])
        rows.append([("🚫 Suspend", f"adm:u:su:{user.id}"), ("❌ Reject", f"adm:u:rj:{user.id}")])
    rows.append(home_nav())
    return keyboard(rows)


def users_list_keyboard(users: Sequence[User]) -> dict[str, object]:
    rows = [[(_user_label(user), f"adm:u:v:{user.id}")] for user in users[:20]]
    rows.append(home_nav())
    return keyboard(rows)


def pending_users_keyboard(users: Sequence[User]) -> dict[str, object]:
    rows: list[list[tuple[str, str]]] = []
    for user in users[:10]:
        rows.append(
            [
                (f"View {_user_label(user)}", f"adm:u:v:{user.id}"),
                ("Approve", f"adm:u:ap:{user.id}"),
            ]
        )
        rows.append(
            [
                ("Reject", f"adm:u:rj:{user.id}"),
                ("Configure", f"adm:u:cfg:{user.id}"),
            ]
        )
    rows.append(home_nav())
    return keyboard(rows)


def role_keyboard(user_id: int) -> dict[str, object]:
    return keyboard(
        [
            [("👤 User", f"adm:role:{user_id}:user"), ("🧑‍💼 Agent", f"adm:role:{user_id}:agent")],
            [
                ("🤝 Partner", f"adm:role:{user_id}:partner"),
                ("🛡 Admin", f"adm:role:{user_id}:admin"),
            ],
            home_nav(),
        ]
    )


def partner_keyboard(user_id: int) -> dict[str, object]:
    return keyboard(
        [
            [
                ("No Partner", f"adm:part:none:{user_id}"),
                ("Search Partner", f"adm:part:search:{user_id}"),
            ],
            [("Use Referral Code", f"adm:part:ref:{user_id}")],
            home_nav(),
        ]
    )


def access_keyboard(user_id: int, access: UserAccessSettings) -> dict[str, object]:
    labels = {
        "dashboard": "Dashboard Access",
        "signal": "Signal Access",
        "autotrade": "AutoTrade Access",
        "oneclick": "One-Click Trade",
        "lembu": "Lembu Mode",
        "analytics": "Analytics",
        "game": "Game UI",
        "partner": "Partner Portal",
        "admin": "Admin Panel",
        "alerts": "Telegram Alerts",
    }
    rows: list[list[tuple[str, str]]] = []
    modules = list(labels)
    for index in range(0, len(modules), 2):
        row = []
        for module in modules[index : index + 2]:
            enabled = bool(getattr(access, ACCESS_MODULES[module]))
            row.append(
                (f"{'✅' if enabled else '❌'} {labels[module]}", f"adm:acc:t:{user_id}:{module}")
            )
        rows.append(row)
    rows.append(
        [("💾 Save Access", f"adm:u:v:{user_id}"), ("🔄 Reset Default", f"adm:acc:reset:{user_id}")]
    )
    rows.append(home_nav())
    return keyboard(rows)


def risk_keyboard(user_id: int, _risk: UserRiskSettings) -> dict[str, object]:
    return keyboard(
        [
            [
                ("Risk %", f"adm:risk:set:{user_id}:risk_per_trade_percent"),
                ("Daily Loss %", f"adm:risk:set:{user_id}:max_daily_loss_percent"),
            ],
            [
                ("Max Positions", f"adm:risk:set:{user_id}:max_open_positions"),
                ("Allowed Symbols", f"adm:risk:set:{user_id}:allowed_symbols"),
            ],
            [
                ("Signal Mode", f"adm:risk:mode:{user_id}:signal"),
                ("Trade Mode", f"adm:risk:mode:{user_id}:trade"),
            ],
            [("Save", f"adm:u:v:{user_id}")],
            home_nav(),
        ]
    )


def settings_keyboard() -> dict[str, object]:
    return keyboard(
        [
            [("Default Risk Settings", "adm:set:default_risk")],
            [("Default Access Settings", "adm:set:default_access")],
            [("Allowed Symbols", "adm:set:allowed_symbols")],
            [("Signal Engine Settings", "adm:set:signal_engine")],
            [("Telegram Alert Settings", "adm:set:telegram_alerts")],
            [("Maintenance Mode", "adm:set:maintenance_mode")],
            home_nav(),
        ]
    )


def completion_settings_keyboard() -> dict[str, object]:
    return keyboard(
        [
            [("Signal Settings", "adm:sigsettings"), ("Risk Limits", "adm:risklimits")],
            [("Bot Settings", "adm:botsettings"), ("Logs", "adm:logs")],
            [("Manual Signal", "adm:manual"), ("Broadcast", "adm:broadcast")],
            home_nav(),
        ]
    )


def logs_keyboard() -> dict[str, object]:
    return keyboard(
        [
            [("Bot Events", "adm:logs:events"), ("Admin Actions", "adm:logs:admin")],
            [("Signal Deliveries", "adm:logs:signals"), ("Trade Results", "adm:logs:trades")],
            home_nav(),
        ]
    )


def reason_keyboard(kind: str, user_id: int) -> dict[str, object]:
    reasons = (
        ["Invalid UID", "Missing API", "Duplicate Account", "Not Under Partner", "Other"]
        if kind == "reject"
        else ["Risk Issue", "Invalid API", "Payment Issue", "Abuse", "Manual Review", "Other"]
    )
    rows = [[(reason, f"adm:reason:{kind}:{user_id}:{_reason_code(reason)}")] for reason in reasons]
    rows.append(home_nav())
    return keyboard(rows)


def confirm_keyboard(action: str, user_id: int, reason_code: str = "none") -> dict[str, object]:
    return keyboard(
        [
            [
                ("Yes, confirm", f"adm:confirm:{action}:{user_id}:{reason_code}"),
                ("Cancel", f"adm:u:v:{user_id}"),
            ],
            home_nav(),
        ]
    )


def configure_keyboard(user_id: int) -> dict[str, object]:
    return keyboard(
        [
            [("Role", f"adm:rolemenu:{user_id}"), ("Partner", f"adm:partner:{user_id}")],
            [("Access Modules", f"adm:access:{user_id}"), ("Risk Settings", f"adm:risk:{user_id}")],
            [("Approve User", f"adm:u:ap:{user_id}")],
            home_nav(),
        ]
    )


def _user_label(user: User) -> str:
    name = (
        user.telegram_username
        or user.display_name
        or user.bitunix_uid
        or str(user.telegram_id or user.id)
    )
    return f"{name} ({user.status})"


def _reason_code(reason: str) -> str:
    return reason.lower().replace(" ", "_")
