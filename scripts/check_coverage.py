"""Enforce branch coverage for every required ToonForge package.

Usage: ``python scripts/check_coverage.py coverage.json`` after ``coverage json``.
The input is coverage.py's JSON report; no source files are omitted by this gate.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REQUIRED_PACKAGES = (
    "accounts",
    "audio_fx",
    "config",
    "core",
    "cli",
    "env",
    "jobs",
    "library",
    "licensing",
    "observability",
    "providers",
    "storage",
)
MINIMUM_PERCENT = 85.0


def _percentage(summary: dict[str, Any]) -> tuple[float, int, int]:
    statements = int(summary.get("num_statements", 0))
    branches = int(summary.get("num_branches", 0))
    missing = int(summary.get("missing_lines", 0)) + int(summary.get("missing_branches", 0))
    total = statements + branches
    covered = total - missing
    return (100.0 * covered / total if total else 100.0), covered, total


def package_coverage(report: dict[str, Any]) -> dict[str, tuple[float, int, int]]:
    packages: dict[str, list[int]] = {}
    for filename, data in report.get("files", {}).items():
        normalized = filename.replace("\\", "/")
        marker = "src/toonforge/"
        if marker not in normalized:
            continue
        relative = normalized.split(marker, 1)[1]
        parts = relative.split("/")
        package = parts[0] if len(parts) > 1 else "toonforge"
        summary = data.get("summary", {})
        _percent, covered, total = _percentage(summary)
        values = packages.setdefault(package, [0, 0])
        values[0] += covered
        values[1] += total
    return {
        package: (
            100.0 * covered / total if total else 100.0,
            covered,
            total,
        )
        for package, (covered, total) in packages.items()
    }


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("Usage: python scripts/check_coverage.py coverage.json", file=sys.stderr)
        return 2
    report = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    coverage = package_coverage(report)
    failed = False
    for package in REQUIRED_PACKAGES:
        if package not in coverage:
            print(f"FAIL {package}: package missing from coverage report")
            failed = True
            continue
        percent, covered, total = coverage[package]
        status = "PASS" if percent >= MINIMUM_PERCENT else "FAIL"
        print(f"{status} {package}: {percent:.2f}% ({covered}/{total} covered+branches)")
        failed = failed or percent < MINIMUM_PERCENT
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
