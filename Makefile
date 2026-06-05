SHELL := /usr/bin/env bash

.PHONY: db-up db-down db-status db-logs db-migrate db-backup db-restore db-reset-local db-shell test

db-up:
	./scripts/db_start.sh

db-down:
	./scripts/db_stop.sh

db-status:
	./scripts/db_status.sh

db-logs:
	docker compose logs -f postgres

db-migrate:
	./scripts/db_migrate.sh

db-backup:
	./scripts/db_backup.sh

db-restore:
	@test -n "$(FILE)" || (echo "Usage: make db-restore FILE=backups/example.sql" && exit 1)
	./scripts/db_restore.sh "$(FILE)"

db-reset-local:
	./scripts/db_reset_local.sh

db-shell:
	@test -f .env || (echo "Missing .env. Create it first: cp .env.example .env" && exit 1)
	@set -a; source .env; set +a; docker compose exec postgres psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"

test:
	pytest
