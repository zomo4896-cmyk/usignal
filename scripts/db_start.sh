#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

if [[ ! -f .env ]]; then
  echo "Missing .env. Create it first: cp .env.example .env"
  exit 1
fi

set -a
source .env
set +a

docker compose up -d postgres

echo "Waiting for PostgreSQL health..."
for _ in $(seq 1 30); do
  status="$(docker inspect --format='{{.State.Health.Status}}' bitunix_bot_postgres 2>/dev/null || true)"
  if [[ "$status" == "healthy" ]]; then
    docker compose ps postgres
    echo "PostgreSQL is healthy."
    echo "Next migration command: docker compose --profile tools run --rm db-migrate"
    exit 0
  fi
  sleep 2
done

echo "PostgreSQL did not become healthy in time. Check logs with: docker compose logs postgres"
exit 1
