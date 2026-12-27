from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_ci_matrix_and_release_workflow_cover_required_platforms() -> None:
    ci = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    matrix = ci["jobs"]["verify"]["strategy"]["matrix"]
    assert set(matrix["os"]) == {"ubuntu-latest", "windows-latest"}
    assert set(matrix["python-version"]) == {"3.10", "3.11", "3.12"}
    steps = ci["jobs"]["verify"]["steps"]
    assert any("check_coverage.py" in step.get("run", "") for step in steps)
    release = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8"))
    assert {"build", "publish"} <= set(release["jobs"])
    assert "twine upload" in release["jobs"]["publish"]["steps"][-1]["run"]
