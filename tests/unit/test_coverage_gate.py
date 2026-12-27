from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.check_coverage import REQUIRED_PACKAGES  # noqa: E402

SCRIPT = ROOT / "scripts" / "check_coverage.py"


def _report(low_package: str | None = None, omit_package: str | None = None) -> dict[str, object]:
    files: dict[str, object] = {}
    for package in REQUIRED_PACKAGES:
        if package == omit_package:
            continue
        missing = 50 if package == low_package else 0
        files[f"src/toonforge/{package}/__init__.py"] = {
            "summary": {
                "num_statements": 100,
                "num_branches": 0,
                "missing_lines": missing,
                "missing_branches": 0,
            }
        }
    return {"files": files}


def _run(report: dict[str, object], tmp_path: Path) -> subprocess.CompletedProcess[str]:
    path = tmp_path / "coverage.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(path)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_coverage_gate_accepts_all_required_packages(tmp_path: Path) -> None:
    result = _run(_report(), tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS accounts" in result.stdout


def test_coverage_gate_rejects_low_and_missing_packages(tmp_path: Path) -> None:
    result = _run(_report(low_package="core", omit_package="storage"), tmp_path)
    assert result.returncode == 1
    assert "FAIL core" in result.stdout
    assert "FAIL storage: package missing" in result.stdout
