from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_compose_keeps_postgres_private_and_uses_env_file() -> None:
    compose = (ROOT / "docker-compose.yml").read_text()
    postgres_section = compose.split("  postgres:", 1)[1].split("  db-migrate:", 1)[0]

    assert "env_file: .env" in postgres_section
    assert "ports:" not in postgres_section
    assert "5432:5432" not in postgres_section
    assert "postgres_data:/var/lib/postgresql/data" in postgres_section
    assert "pg_isready" in postgres_section


def test_compose_migration_service_uses_tools_profile() -> None:
    compose = (ROOT / "docker-compose.yml").read_text()
    migrate_section = compose.split("  db-migrate:", 1)[1].split("  caddy:", 1)[0]

    assert "env_file: .env" in migrate_section
    assert "command: alembic upgrade head" in migrate_section
    assert "condition: service_healthy" in migrate_section
    assert "profiles:" in migrate_section
    assert "- tools" in migrate_section


def test_env_is_ignored_and_example_is_kept() -> None:
    gitignore = (ROOT / ".gitignore").read_text()

    assert ".env" in gitignore
    assert ".env.*" in gitignore
    assert "!.env.example" in gitignore


def test_database_scripts_exist_and_keep_destructive_actions_guarded() -> None:
    scripts = {
        "db_start.sh",
        "db_stop.sh",
        "db_status.sh",
        "db_migrate.sh",
        "db_backup.sh",
        "db_restore.sh",
        "db_reset_local.sh",
    }

    for name in scripts:
        path = ROOT / "scripts" / name
        assert path.exists(), f"missing {name}"
        assert path.read_text().startswith("#!/usr/bin/env bash")

    reset_script = (ROOT / "scripts" / "db_reset_local.sh").read_text()
    restore_script = (ROOT / "scripts" / "db_restore.sh").read_text()

    assert "RESET_LOCAL_DB" in reset_script
    assert "docker volume rm" in reset_script
    assert "RESTORE_DB" in restore_script
    assert "POSTGRES_PASSWORD" not in reset_script
    assert "POSTGRES_PASSWORD" not in restore_script
