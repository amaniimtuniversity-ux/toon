from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from typer.testing import CliRunner

from toonforge.accounts.database import MIGRATIONS, Database
from toonforge.accounts.secret_sources import build_secret_source_chain
from toonforge.accounts.service import AccountService
from toonforge.cli.main import app
from toonforge.env.hardware import EnvironmentDetector
from toonforge.storage.workspace import Workspace


def test_secret_source_precedence_and_hosted_adapters(tmp_path: Path) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("GROQ_API_KEY=dotenv-secret\n", encoding="utf-8")
    chain = build_secret_source_chain(
        environ={"GROQ_API_KEY": "environment-secret"}, dotenv_path=dotenv
    )
    assert chain.get("groq") == "environment-secret"
    chain = build_secret_source_chain(environ={}, dotenv_path=dotenv)
    assert chain.get("groq") == "dotenv-secret"
    colab = build_secret_source_chain(
        environment="colab",
        environ={},
        dotenv_path=tmp_path / "missing",
        colab_getter=lambda key: "colab-secret" if key == "GROQ_API_KEY" else None,
    )
    assert colab.get("groq") == "colab-secret"
    kaggle = build_secret_source_chain(
        environment="kaggle",
        environ={},
        dotenv_path=tmp_path / "missing",
        kaggle_getter=lambda key: "kaggle-secret" if key == "GROQ_API_KEY" else None,
    )
    assert kaggle.get("groq") == "kaggle-secret"


def test_account_storage_injection_migrations_and_vault_boundary(
    workspace: Workspace, tmp_path: Path
) -> None:
    database = Database(workspace.accounts_db())
    service = AccountService(workspace, storage=database)
    assert service.storage is database
    user = service.register("storage-user", "abcdefghijkl1")
    service.vault.set(user.id, "groq", "full-secret")
    assert service.vault.get(user.id, "groq") == {"provider": "GROQ", "last4": "cret"}
    assert service.provider_secret(user.id, "groq") == "full-secret"
    with closing(database.connect()) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 2
    database.migrate()

    old_path = tmp_path / "old.sqlite3"
    connection = sqlite3.connect(old_path)
    connection.executescript(MIGRATIONS[0][1])
    connection.execute("PRAGMA user_version = 1")
    connection.commit()
    connection.close()
    migrated = Database(old_path)
    with closing(migrated.connect()) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 2
        indexes = connection.execute("PRAGMA index_list(sessions)").fetchall()
    assert any(row[1] == "idx_sessions_user" for row in indexes)


def test_other_cloud_detection() -> None:
    cases = [
        ({"AWS_EXECUTION_ENV": "AWS_Lambda"}, "aws"),
        ({"AZURE_FUNCTIONS_ENVIRONMENT": "production"}, "azure"),
        ({"K_SERVICE": "toonforge"}, "gcp"),
        ({"TOONFORGE_CLOUD": "example-cloud"}, "example-cloud"),
    ]
    for environ, expected in cases:
        hardware = EnvironmentDetector(environ=environ, internet_probe=lambda: False).detect(
            check_internet=False
        )
        assert hardware.environment == expected
        assert hardware.cloud_provider == expected


def test_cli_config_profile_env_and_flag_precedence(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text(
        "hardware_profile: STANDARD\n" "jobs:\n  max_retries: 7\n" "logging:\n  level: INFO\n",
        encoding="utf-8",
    )
    cli_workspace = tmp_path / "cli-workspace"
    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "--config",
            str(config),
            "--profile",
            "lite",
            "--hardware-profile",
            "GPU_12GB",
            "--workspace",
            str(cli_workspace),
            "--json",
            "config",
            "show",
        ],
        env={
            "TOONFORGE_LOG_LEVEL": "ERROR",
            "TOONFORGE_WORKSPACE": str(tmp_path / "environment-workspace"),
            "TOONFORGE_ENV_FILE": str(tmp_path / "missing.env"),
        },
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["jobs"]["max_retries"] == 7  # YAML overrides profile lite.
    assert payload["logging"]["level"] == "ERROR"  # Environment overrides YAML.
    assert payload["workspace"] == str(cli_workspace)  # CLI overrides environment.
    assert payload["hardware_profile"] == "GPU_12GB"  # CLI overrides YAML/profile.
    valid = runner.invoke(
        app,
        ["--config", str(config), "--profile", "lite", "config", "validate"],
        env={"TOONFORGE_ENV_FILE": str(tmp_path / "missing.env")},
    )
    assert valid.exit_code == 0, valid.output


def test_cli_provider_explain_uses_config_preferences(tmp_path: Path) -> None:
    config = tmp_path / "providers.yaml"
    config.write_text(
        "providers:\n  text:\n    - provider: mock-text\n      enabled: true\n",
        encoding="utf-8",
    )
    result = CliRunner().invoke(
        app,
        [
            "--config",
            str(config),
            "--workspace",
            str(tmp_path / "provider-workspace"),
            "--json",
            "providers",
            "explain",
            "text",
        ],
        env={"TOONFORGE_ENV_FILE": str(tmp_path / "missing.env")},
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert "enabled preference rank 1" in payload["explanation"]
    assert payload["resolution"]["choices"][0]["spec"]["name"] == "mock-text"
