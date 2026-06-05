# Deployment Plan

## Target Environment

Ubuntu VPS with Docker, Docker Compose, a domain/subdomain, Telegram bot token/chat ID, and Bitunix public market data.

## VPS Sizing

Small test: 1 vCPU, 1 GB RAM, 20 GB disk. Recommended production: 2 vCPU, 2-4 GB RAM, 40+ GB SSD. Database growth depends on approved symbols, timeframes, candle frequency, retention, and signal/event logs.

## Server Preparation

```bash
sudo apt update
sudo apt upgrade -y
sudo apt install -y ca-certificates curl gnupg ufw git openssl
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
sudo ufw status
```

## Clone And Configure

```bash
git clone <repo-url>
cd bitunix-curated-futures-signal-bot
cp .env.example .env
nano .env
openssl rand -hex 32
```

Required `.env` includes `DATABASE_URL`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `ADMIN_API_KEY`, `DOMAIN`, `APPROVED_SIGNAL_SYMBOLS`, `TIMEFRAMES=15m,1h,4h`, and `TELEGRAM_DRY_RUN=true`.

## DNS And Caddy

Point the A record to the VPS IP. On a dedicated VPS, set `DOMAIN`, run with
`--profile edge`, expose only ports 80/443, and let Caddy obtain HTTPS certificates
automatically.

On the CryptoMentor VPS, do not run U Signal Caddy. CryptoMentor already owns the
public nginx edge on ports 80/443. Run U Signal with
`docker-compose.cryptomentor-vps.yml`, publish the app only on `127.0.0.1:8011`,
and add `docs/cryptomentor-cohost-nginx.conf` to the host nginx config for the
chosen subdomain.

## First Deployment

```bash
docker compose build
docker compose up -d postgres
docker compose exec postgres pg_isready -U $POSTGRES_USER -d $POSTGRES_DB
docker compose run --rm app alembic upgrade head
docker compose --profile edge up -d
docker compose logs -f app
```

## CryptoMentor Co-Hosted Deployment

Use this mode when U Signal is deployed to the same VPS as CryptoMentor:

```bash
cd /opt/u-signal
cp .env.example .env
# set COMPOSE_PROJECT_NAME=usignal, DOMAIN=signals.cryptomentor.id, and secrets
docker compose -f docker-compose.yml -f docker-compose.cryptomentor-vps.yml build
docker compose -f docker-compose.yml -f docker-compose.cryptomentor-vps.yml up -d postgres
docker compose -f docker-compose.yml -f docker-compose.cryptomentor-vps.yml --profile tools run --rm db-migrate
docker compose -f docker-compose.yml -f docker-compose.cryptomentor-vps.yml up -d app
curl http://127.0.0.1:8011/health
```

Then install the nginx server block from `docs/cryptomentor-cohost-nginx.conf`,
run `sudo nginx -t`, and reload nginx. Keep U Signal's Caddy service stopped in
this mode.

## Smoke Tests

```bash
curl https://your-domain.com/health
curl -H "X-Admin-API-Key: your_admin_key" https://your-domain.com/api/v1/status
curl -H "X-Admin-API-Key: your_admin_key" https://your-domain.com/api/v1/symbols
curl -H "X-Admin-API-Key: your_admin_key" "https://your-domain.com/api/v1/signals?limit=10"
curl -X POST -H "X-Admin-API-Key: your_admin_key" https://your-domain.com/api/v1/telegram/test
```

## Dry-Run Rollout

Start with `TELEGRAM_DRY_RUN=true`, confirm warmup, WebSocket candles, active/ignored symbols, scoring, Telegram formatting, and duplicate suppression. Then set `TELEGRAM_DRY_RUN=false` and restart with `docker compose up -d`.

## Monitoring

Use `docker compose ps`, `docker compose logs -f app`, `/health`, `/api/v1/status`, latest candle time, WebSocket message time, Telegram errors, and disk usage.

## Backups

```bash
mkdir -p backups
docker compose exec -T postgres pg_dump -U $POSTGRES_USER $POSTGRES_DB > backups/bitunix_bot_$(date +%F_%H-%M).sql
cat backups/backup_file.sql | docker compose exec -T postgres psql -U $POSTGRES_USER $POSTGRES_DB
```

Use daily cron backup, off-server copy, and monthly restore test.

## Update And Rollback

```bash
git pull
docker compose build app
docker compose run --rm app alembic upgrade head
docker compose up -d
```

Rollback: backup first, checkout a previous commit, rebuild, and run supported Alembic downgrades only after testing.

## Production Checklist

- [ ] `.env` not committed
- [ ] `TELEGRAM_DRY_RUN` tested
- [ ] strong `ADMIN_API_KEY`
- [ ] strong `POSTGRES_PASSWORD`
- [ ] only 22, 80, 443 open
- [ ] database not public
- [ ] app port not public
- [ ] HTTPS working
- [ ] health and status working
- [ ] Telegram test works
- [ ] approved symbols validated
- [ ] unsupported symbols ignored
- [ ] GOSS and risk levels appear
- [ ] duplicate suppression works
- [ ] logs do not expose secrets
- [ ] backups configured
