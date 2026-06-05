#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

echo "WARNING: this destroys local PostgreSQL data. Never run this on production."
read -r -p "Type RESET_LOCAL_DB to continue: " confirm
if [[ "$confirm" != "RESET_LOCAL_DB" ]]; then
  echo "Reset cancelled."
  exit 1
fi

project_name="${COMPOSE_PROJECT_NAME:-$(basename "$PWD")}"
volume_name="${project_name}_postgres_data"

docker compose down
docker volume rm "$volume_name" 2>/dev/null || true
docker compose up -d postgres
docker compose --profile tools run --rm db-migrate

echo "Local database reset and migrations completed."
