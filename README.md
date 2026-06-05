# bitunix-curated-futures-signal-bot

Signal-only Bitunix Futures alerting for a curated list of approved USDT futures symbols. The bot validates the approved universe against Bitunix public trading pairs, stores market data and scored signals in PostgreSQL, exposes a FastAPI admin API, and sends Telegram alerts in dry-run or live-alert mode.

This project does not place trades, change leverage, open positions, or use private exchange API keys.

See also:
- [PLAN.md](PLAN.md)
- [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md)
- [DEPLOYMENT_PLAN.md](DEPLOYMENT_PLAN.md)

## Architecture

```mermaid
flowchart LR
  BR["Bitunix REST/WebSocket"] --> MDC["Market Data Collector"]
  MDC --> PG[(PostgreSQL)]
  PG --> SE["Signal Engine"]
  SE --> RG["Risk + GOSS Scoring"]
  RG --> TG["Telegram Bot API"]
  TG --> TC["Telegram Channel/Group/User"]
  API["FastAPI Admin API"] --> PG
  API --> HS["Runtime Health Service"]
```

## How To Build And Run Safely

1. Start with `TELEGRAM_DRY_RUN=true`.
2. Use only `APPROVED_SIGNAL_SYMBOLS`.
3. Start with `TIMEFRAMES=15m,1h,4h`.
4. Run symbol validation.
5. Confirm Bitunix warmup works.
6. Confirm WebSocket updates arrive.
7. Confirm active and ignored symbols are correct.
8. Confirm Telegram formatting.
9. Confirm duplicate suppression.
10. Confirm GOSS and risk values look reasonable.
11. Only then set `TELEGRAM_DRY_RUN=false`.

Never add live trading without paper trading, risk limits, max daily loss, max position size, a kill switch, and manual approval mode.

## Local Development

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m pytest
python -m ruff check .
python -c "import app.main; import app.services.runtime"
```

## CLI

```powershell
python -m app.services.runtime validate-symbols
python -m app.services.runtime reload-symbols
python -m app.services.runtime warmup
python -m app.services.runtime score-test-signal
python -m app.services.runtime send-test-telegram
python -m app.services.runtime run-worker
```

## Telegram Admin User Management

The Telegram admin panel is available through `/admin` when command polling is enabled.

Required settings:

```env
TELEGRAM_ENABLE_COMMANDS=true
TELEGRAM_ADMIN_IDS=123456789,987654321
ADMIN_SESSION_TTL_MINUTES=15
```

`TELEGRAM_ADMIN_USER_IDS` is still supported for backward compatibility. Admin access is
also allowed for approved DB users with role `admin` and `admin_panel_access=true`.

Apply the admin-user migration before enabling live use:

```bash
docker compose --profile tools run --rm db-migrate
docker compose up -d --build
```

The admin flow supports add/find/pending users, approval/rejection, suspend/unsuspend,
role and partner assignment, access toggles, risk settings, basic settings, and audit logs.
AutoTrade remains disabled by default and cannot be enabled unless the user is approved,
has a Bitunix UID, has verified API access, and has accepted the risk disclaimer.

## Button-First Account Signal Bot

When `TELEGRAM_ENABLE_COMMANDS=true`, users interact mostly through inline buttons. Keep slash
commands limited to `/start` for users and `/admin` for authorized admins.

User flow:

1. New users tap `/start`; the bot creates a pending access request and notifies admins.
2. Approved users see the main menu: Add Account, My Accounts, Get New Signal, Active Trades,
   Update Balance, and Help.
3. Account setup collects account name, current balance, leverage, and max trade amount after
   leverage. The bot validates exposure and shows estimated margin.
4. Signals are selected for a chosen account. The bot calculates margin from saved account settings
   and lets the user follow, skip, or request another signal.
5. Followed signals create active trade records. The monitor checks TP/SL using the configured
   market data provider and asks the user to update balance after a TP/SL event.

Admin completion flows:

- Signal Settings: delivery on/off, daily limit, one-active-trade-per-account, cooldown, mock
  signal mode, and manual signal creation.
- Risk Limits: min/max leverage, max exposure, max margin percent, min balance, and active-trade
  limits.
- Bot Settings: maintenance mode and mock market-data mode.
- Broadcast: confirm and send a message to approved users with Telegram IDs.
- Logs: recent bot events, admin actions, signal deliveries, and trade results.

Manual signals are stored in the existing `signals` table with `strategy=manual-admin-signal` and
metadata in `payload`. They are informational only and never execute trades.

Additional env vars:

```env
SIGNAL_PROVIDER=existing
MARKET_DATA_PROVIDER=ticker
TRADE_MONITOR_INTERVAL_SECONDS=30
```

Use `SIGNAL_PROVIDER=mock` or `MARKET_DATA_PROVIDER=mock` only in non-production development.
Mock/dev signals are labelled in Telegram output and must not be treated as production trading
recommendations.

## Docker

```bash
cp .env.example .env
docker compose build
docker compose up -d postgres
docker compose run --rm app alembic upgrade head
docker compose --profile edge up -d
docker compose logs -f app
```

Only Caddy exposes `80/443`; PostgreSQL and the app port stay inside Docker.
When co-hosting on the CryptoMentor VPS, do not use `--profile edge`; use
`docker-compose.cryptomentor-vps.yml` and let the existing host nginx own `80/443`.

## API

`GET /health` is public. Admin routes require `X-Admin-API-Key`.

```bash
curl https://signals.example.com/health
curl -H "X-Admin-API-Key: $ADMIN_API_KEY" https://signals.example.com/api/v1/status
curl -H "X-Admin-API-Key: $ADMIN_API_KEY" https://signals.example.com/api/v1/symbols
curl -H "X-Admin-API-Key: $ADMIN_API_KEY" "https://signals.example.com/api/v1/signals?limit=10"
curl -X POST -H "X-Admin-API-Key: $ADMIN_API_KEY" https://signals.example.com/api/v1/telegram/test
```

## GOSS

Game Optimal Signal Score is an explainable heuristic. It combines estimated win probability, payoff asymmetry, expected value, Kelly/fractional Kelly, volatility, liquidity, regime quality, confluence, regret, and ruin-risk proxy. It does not guarantee profitability.

## Signal Quality Learning

The bot stores every generated candidate, including rejected candidates, with a model/scoring
version and rejection reason. The default scorer is `rule_goss_v1`; it is offline, auditable, and
does not mutate live thresholds after each signal.

Quality gates are configured through `.env`:

```env
MIN_QUALITY_SCORE=60
MIN_EXPECTED_VALUE=0
MIN_RISK_REWARD_2=1.5
MIN_PROBABILITY_WIN=0.50
MAX_DAILY_SIGNALS=25
MAX_OPEN_SIGNALS_PER_SYMBOL=3
SIGNAL_EXPIRY_MINUTES=240
MODEL_AUTO_PROMOTION_ENABLED=false
ACTIVE_MODEL_VERSION=rule_goss_v1
```

Operational commands:

```bash
python -m app.services.runtime reconcile-signals --date 2026-06-04 --dry-run
python -m app.services.runtime reconcile-signals --symbol BTCUSDT
python -m app.services.runtime eod-summary --date 2026-06-04
python -m app.services.runtime eod-summary --date 2026-06-04 --send
python -m app.services.runtime train-model --start 2026-06-01 --end 2026-06-30
python -m app.services.runtime evaluate-model --version rule_goss_v1_20260630235500
python -m app.services.runtime promote-model --version rule_goss_v1_20260630235500
```

Reconciliation uses stored candles to label sent/open signals as win, loss, breakeven, expired,
or open. If both TP and SL are touched in the same candle, the default is conservative: stop loss
first unless lower-timeframe evidence is added later. Missing data never counts as a win.

Suggested VPS timer examples:

```cron
*/15 * * * * cd /opt/bitunix-curated-futures-signal-bot && docker compose exec -T app python -m app.services.runtime reconcile-signals
55 23 * * * cd /opt/bitunix-curated-futures-signal-bot && docker compose exec -T app python -m app.services.runtime eod-summary --date $(date +\%F) --send
```

Docker deployment flow:

```bash
docker compose build
docker compose --profile edge up -d
docker compose exec app alembic upgrade head
docker compose exec app python -m app.services.runtime reconcile-signals --dry-run
docker compose exec app python -m app.services.runtime eod-summary --date YYYY-MM-DD
```

CryptoMentor co-host flow:

```bash
docker compose -f docker-compose.yml -f docker-compose.cryptomentor-vps.yml build
docker compose -f docker-compose.yml -f docker-compose.cryptomentor-vps.yml up -d postgres
docker compose -f docker-compose.yml -f docker-compose.cryptomentor-vps.yml --profile tools run --rm db-migrate
docker compose -f docker-compose.yml -f docker-compose.cryptomentor-vps.yml up -d app
curl http://127.0.0.1:8011/health
```

Add `docs/cryptomentor-cohost-nginx.conf` to the host nginx config for
`signals.cryptomentor.id`, then run `sudo nginx -t` and reload nginx.

## Backups

```bash
mkdir -p backups
docker compose exec -T postgres pg_dump -U $POSTGRES_USER $POSTGRES_DB > backups/bitunix_bot_$(date +%F_%H-%M).sql
cat backups/backup_file.sql | docker compose exec -T postgres psql -U $POSTGRES_USER $POSTGRES_DB
```

Back up any future model artifacts alongside the PostgreSQL dump before promoting a new scorer.

## Risk Disclaimer

Signals are informational only and are not financial advice. Crypto futures are risky. The system never places trades.
