#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

if [[ $# -ne 1 ]]; then
  echo "Usage: ./scripts/db_restore.sh backups/backup_file.sql"
  exit 1
fi

backup_file="$1"
if [[ ! -f "$backup_file" ]]; then
  echo "Backup file not found: $backup_file"
  exit 1
fi

if [[ ! -f .env ]]; then
  echo "Missing .env. Create it first: cp .env.example .env"
  exit 1
fi

set -a
source .env
set +a

read -r -p "Restore $backup_file into $POSTGRES_DB? Type RESTORE_DB to continue: " confirm
if [[ "$confirm" != "RESTORE_DB" ]]; then
  echo "Restore cancelled."
  exit 1
fi

docker compose exec -T postgres psql -U "$POSTGRES_USER" "$POSTGRES_DB" < "$backup_file"
echo "Restore completed."
