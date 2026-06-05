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

mkdir -p backups
timestamp="$(date +%F_%H-%M)"
output="backups/bitunix_bot_${timestamp}.sql"

docker compose exec -T postgres pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" > "$output"
echo "Backup written to $output"
