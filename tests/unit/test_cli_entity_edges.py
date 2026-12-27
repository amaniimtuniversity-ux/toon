from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from toonforge.cli.main import app


def _json(runner: CliRunner, workspace: Path, *args: str):
    result = runner.invoke(app, ["--workspace", str(workspace), "--json", *args])
    assert result.exit_code == 0, f"{args}: {result.output}\n{result.exception or ''}"
    return json.loads(result.stdout)


def _error(runner: CliRunner, workspace: Path, *args: str) -> str:
    result = runner.invoke(app, ["--workspace", str(workspace), "--json", *args])
    assert result.exit_code != 0, args
    return result.output


def test_location_and_prop_cli_workflows_and_validation(tmp_path: Path) -> None:
    runner = CliRunner()
    workspace = tmp_path / "entities"
    series = _json(runner, workspace, "series", "create", "Entity Show")
    series_id = series["id"]
    location = _json(
        runner,
        workspace,
        "location",
        "add",
        series_id,
        "Park",
        "--alias",
        "पार्क",
        "--description",
        "outdoor",
    )
    assert _json(runner, workspace, "location", "list", series_id)[0]["id"] == location["id"]
    assert _json(runner, workspace, "location", "show", series_id, location["id"])["name"] == "Park"
    edited = _json(
        runner,
        workspace,
        "location",
        "edit",
        series_id,
        location["id"],
        "--description",
        "indoor",
    )
    assert edited["current_version"] == 2
    assert len(_json(runner, workspace, "location", "history", series_id, location["id"])) == 2
    assert (
        _json(runner, workspace, "location", "rollback", series_id, location["id"], "1")[
            "description"
        ]
        == "outdoor"
    )
    assert "Provide a name" in _error(
        runner, workspace, "location", "edit", series_id, location["id"]
    )

    prop = _json(
        runner,
        workspace,
        "prop",
        "add",
        series_id,
        "Sword",
        "--alias",
        "तलवार",
    )
    assert _json(runner, workspace, "prop", "list", series_id)[0]["id"] == prop["id"]
    assert _json(runner, workspace, "prop", "show", series_id, prop["id"])["name"] == "Sword"
    edited_prop = _json(
        runner,
        workspace,
        "prop",
        "edit",
        series_id,
        prop["id"],
        "--name",
        "Magic Sword",
    )
    assert edited_prop["current_version"] == 2
    assert len(_json(runner, workspace, "prop", "history", series_id, prop["id"])) == 2
    assert (
        _json(runner, workspace, "prop", "rollback", series_id, prop["id"], "1")["name"] == "Sword"
    )
    assert "Provide a name" in _error(runner, workspace, "prop", "edit", series_id, prop["id"])


def test_cli_error_paths_and_corrupt_session_recovery(tmp_path: Path) -> None:
    runner = CliRunner()
    workspace = tmp_path / "errors"
    assert "Unknown capability" in _error(
        runner, workspace, "providers", "explain", "not-a-capability"
    )
    assert "Unknown capability" in _error(
        runner, workspace, "providers", "test", "not-a-capability"
    )
    series = _json(runner, workspace, "series", "create", "Errors")
    assert "Provide at least one" in _error(runner, workspace, "series", "edit", series["id"])
    source = workspace / "input.wav"
    source.write_bytes(b"not audio")
    assert "Provide an output" in _error(
        runner, workspace, "fx", "apply", str(source), "--preset", "Robot"
    )
    assert "requires an input" in _error(
        runner, workspace, "fx", "from-text", "robot", "--output", str(workspace / "out.wav")
    )
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / ".session").write_text("not encrypted json", encoding="utf-8")
    recovered = _json(runner, workspace, "user", "whoami")
    assert recovered["userid"]
