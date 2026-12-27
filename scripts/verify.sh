#!/usr/bin/env bash
# Run the local foundation quality gate without network access.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:${PYTHONPATH}}"

python -m black --check src tests scripts
python -m ruff check src tests scripts
python -m mypy src scripts
lint-imports
python -m pytest -q
python -m pytest --cov=toonforge --cov-branch --cov-report=term --cov-fail-under=85 -q
COVERAGE_JSON="${TMPDIR:-/tmp}/toonforge-coverage.json"
coverage json -o "${COVERAGE_JSON}"
python scripts/check_coverage.py "${COVERAGE_JSON}"
python -m toonforge.cli.main doctor --no-internet
