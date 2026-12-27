from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from toonforge.cli.main import app


def test_cli_help_and_schema(tmp_path: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    output = tmp_path / "schema.json"
    result = runner.invoke(
        app, ["--workspace", str(tmp_path), "--json", "schema", "export", "--output", str(output)]
    )
    assert result.exit_code == 0, result.output
    assert "models" in json.loads(output.read_text())


def test_cli_solo_series_and_resolve(tmp_path: Path) -> None:
    runner = CliRunner()
    workspace = str(tmp_path / "cli-workspace")
    assert (
        runner.invoke(app, ["--workspace", workspace, "series", "create", "Solo Show"]).exit_code
        == 0
    )
    result = runner.invoke(
        app,
        [
            "--workspace",
            workspace,
            "--json",
            "character",
            "add",
            "Solo Show",
            "Chintu",
            "--alias",
            "चिंटू",
        ],
    )
    assert result.exit_code == 0, result.output
    result = runner.invoke(
        app, ["--workspace", workspace, "--json", "resolve", "चिंटू", "--series", "Solo Show"]
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["status"] == "resolved"
