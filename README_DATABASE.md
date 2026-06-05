# Database Startup Guide

## Overview

PostgreSQL is the primary database for this Bitunix futures signal bot. It stores candles, tickers, generated signals, risk and game-optimal scoring breakdowns, bot events, approved symbols, and strategy state. The current application schema also includes user/admin access tables for approval workflows and audit logging.

PostgreSQL runs privately inside Docker. The Compose file does not publish port `5432`, so the database is reachable only by containers on the same Docker network.

The database foundation is intentionally signal-only: it stores signal data and user access settings, but it does not place trades or expose a public PostgreSQL endpoint.

## First-Time Setup

Create the environment file:

```bash
cp .env.example .env
nano .env
```

Generate strong secrets before production use:

```bash
openssl rand -hex 32
```

Start PostgreSQL:

```bash
make db-up
```

Or:

```bash
./scripts/db_start.sh
```

Run migrations:

```bash
make db-migrate
```

Or:

```bash
./scripts/db_migrate.sh
```

Check status:

```bash
make db-status
```

## Manual Docker Commands

```bash
docker compose up -d postgres
docker compose ps
docker compose logs -f postgres
docker compose --profile tools run --rm db-migrate
```

## Database Connection String

Inside Docker, use:

```text
postgresql+asyncpg://botuser:password@postgres:5432/bitunix_bot
```

`postgres` is the Docker service name. Do not use `localhost` from inside the app container, and do not expose `5432` publicly.

## Verify Database

```bash
docker compose exec postgres pg_isready -U botuser -d bitunix_bot
docker compose exec postgres psql -U botuser -d bitunix_bot -c "\dt"
docker compose exec postgres psql -U botuser -d bitunix_bot -c "SELECT COUNT(*) FROM candles;"
```

## Backup

```bash
make db-backup
```

Manual backup:

```bash
mkdir -p backups
docker compose exec -T postgres pg_dump -U $POSTGRES_USER $POSTGRES_DB > backups/bitunix_bot_$(date +%F_%H-%M).sql
```

## Restore

```bash
make db-restore FILE=backups/backup_file.sql
```

Manual restore:

```bash
cat backups/backup_file.sql | docker compose exec -T postgres psql -U $POSTGRES_USER $POSTGRES_DB
```

## Reset Local Database

```bash
make db-reset-local
```

This destroys local database data and reruns migrations. Never run reset on production.

## Production VPS Notes

Expose only ports `22`, `80`, and `443` on the VPS firewall. PostgreSQL port `5432` must stay private.

Use a strong `POSTGRES_PASSWORD`, back up daily, copy backups off-server, monitor disk usage, and test restore periodically.

## Troubleshooting

Postgres not healthy:

```bash
docker compose logs postgres
docker compose ps
```

Check `.env`, volume permissions, and disk space.

App cannot connect:

Verify `DATABASE_URL`, use `postgres` as the hostname inside Docker, ensure app and Postgres share the `backend` network, and run migrations.

Alembic fails:

Check `DATABASE_URL`, confirm Postgres is healthy, verify app imports, and inspect migration files.

Volume already has old credentials:

`POSTGRES_USER` and `POSTGRES_PASSWORD` are applied only on first database initialization. For local-only data, reset the volume. In production, do not delete the volume without a verified backup.

## Zero-To-Database Commands

```bash
cp .env.example .env
nano .env
make db-up
make db-migrate
make db-status
```

Raw Docker equivalent:

```bash
docker compose up -d postgres
docker compose ps
docker compose --profile tools run --rm db-migrate
docker compose exec postgres pg_isready -U botuser -d bitunix_bot
docker compose exec postgres psql -U botuser -d bitunix_bot -c "\dt"
```
