from __future__ import annotations

import json

from typer.testing import CliRunner

from toonforge.cli.main import app


def test_cli_register_session_is_encrypted_and_reused(tmp_path) -> None:
    runner = CliRunner()
    workspace = tmp_path / "cli-session"
    result = runner.invoke(
        app,
        ["--workspace", str(workspace), "--json", "user", "register", "alice", "--password-stdin"],
        input="abcdefghijkl1",
    )
    assert result.exit_code == 0, result.output
    session = (workspace / ".session").read_text()
    assert "abcdefghijkl1" not in session
    result = runner.invoke(app, ["--workspace", str(workspace), "--json", "user", "whoami"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["userid"] == "alice"
    assert runner.invoke(app, ["--workspace", str(workspace), "user", "logout"]).exit_code == 0
    assert not (workspace / ".session").exists()
