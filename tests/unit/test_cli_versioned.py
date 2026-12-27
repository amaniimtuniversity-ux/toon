from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from toonforge.cli.main import app


def test_cli_series_location_and_prop_versions(tmp_path: Path) -> None:
    runner = CliRunner()
    workspace = str(tmp_path / "cli-versions")

    def invoke(*args: str):
        result = runner.invoke(app, ["--workspace", workspace, "--json", *args])
        assert result.exit_code == 0, result.output
        return json.loads(result.stdout)

    invoke("series", "create", "Versioned Show")
    invoke("series", "edit", "Versioned Show", "--logline", "second")
    assert len(invoke("series", "history", "Versioned Show")) == 2
    location = invoke("location", "add", "Versioned Show", "Park", "--description", "old")
    invoke("location", "edit", "Versioned Show", location["id"], "--description", "new")
    assert len(invoke("location", "history", "Versioned Show", location["id"])) == 2
    restored = invoke("location", "rollback", "Versioned Show", location["id"], "1")
    assert restored["description"] == "old"
    prop = invoke("prop", "add", "Versioned Show", "Ring")
    invoke("prop", "edit", "Versioned Show", prop["id"], "--description", "new")
    assert len(invoke("prop", "history", "Versioned Show", prop["id"])) == 2
    assert invoke("prop", "rollback", "Versioned Show", prop["id"], "1")["description"] == ""
