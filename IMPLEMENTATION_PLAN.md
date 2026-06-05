# Implementation Plan

## Milestone 0: Repository Foundation

Create structure, pyproject, Ruff, pytest, Dockerfile, Compose, Caddy, `.env.example`.

Acceptance: project installs, tests run, app imports.

## Milestone 1: Config And Logging

Pydantic settings, env validation, safe JSON logging, secret masking.

Acceptance: invalid env fails clearly, secrets never appear in logs.

## Milestone 2: Database

Async SQLAlchemy, Alembic, models, indexes, constraints.

Acceptance: migrations run, upserts and uniqueness work.

## Milestone 3: Bitunix Clients

REST, WebSocket, mappers, rate limiting, reconnect, ping/pong.

Acceptance: mocked payloads parse, reconnect logic exists, invalid payloads handled.

## Milestone 4: Approved Symbol Universe

Fetch trading pairs, validate allowlist, persist active/ignored symbols, expose API.

Acceptance: only approved symbols active, ignored reasons visible.

## Milestone 5: Indicators

EMA, RSI, ATR, volume MA, MACD, Bollinger, volatility, slope.

Acceptance: indicator tests pass.

## Milestone 6: Strategy Engine

Strategy interface, default strategy, long/short rules, candidate model.

Acceptance: long and short fixtures generate signals.

## Milestone 7: Risk Model

ATR stops, targets, R multiples, suggested risk, invalidation.

Acceptance: risk tests pass.

## Milestone 8: Game Optimal Scoring

p estimate, payoff, EV_R, Kelly, fractional Kelly, minimax-style downside, regret, ruin risk proxy, liquidity, regime, final GOSS.

Acceptance: scoring tests pass and breakdown stored.

## Milestone 9: Telegram

Client, formatter, dry-run, retry, rate limiting, command listener.

Acceptance: formatter safe and test message works in dry-run.

## Milestone 10: API

Health, status, symbols, candles, signals, events, runtime, admin auth.

Acceptance: API tests pass and secrets hidden.

## Milestone 11: Docker/VPS

Dockerfile, Compose, Caddy, healthchecks, deployment docs.

Acceptance: Compose runs with private Postgres and Caddy exposing app.

## Milestone 12: Hardening

Duplicate suppression, shutdown, error handling, README, backup instructions.

Acceptance: all checks pass and docs complete.
