# Project Plan

## Objective

Build a single-VPS, signal-only Bitunix Futures bot for a curated approved universe. It validates symbols, collects public market data, evaluates strategy signals, computes risk and GOSS, stores everything in PostgreSQL, exposes an admin API, and sends Telegram alerts.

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

## Data Flow

Startup loads settings, validates approved symbols against Bitunix trading pairs, persists active/ignored symbols, warms candles, starts the WebSocket collector, and starts optional Telegram commands. Candle updates are upserted, indicators are calculated, signals are scored, suppression rules are applied, and Telegram alerts are sent only for allowed signals.

## Approved Universe

The bot only uses `APPROVED_SIGNAL_SYMBOLS`. Unsupported, stopped, cancel-only, and inactive symbols are ignored with reasons in `symbol_universe` and API status.

## Risk And GOSS

Risk uses ATR stops, three ATR targets, R multiples, suggested risk percentage, max risk percentage, and informational position guidance. GOSS is an explainable heuristic combining p estimate, payoff, EV, Kelly, volatility, liquidity, regime, confluence, regret, and ruin-risk proxy.

## VPS Architecture

Docker Compose runs `app`, `postgres`, and `caddy`. PostgreSQL and app ports are internal. Caddy exposes HTTPS.

## Security

No secrets in git, `.env` ignored, admin API key required, safe config only, request logging excludes sensitive headers, Telegram and database secrets are masked, and no live trading code exists.

## Roadmap

Future work may add paper trading, retention jobs, dashboards, alert tuning, richer higher-timeframe context, and only later live trading behind explicit feature flags and risk controls.
