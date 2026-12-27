#!/usr/bin/env bash
# Run a deterministic, local mock episode and print only non-secret status.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:${PYTHONPATH}}"
WORKSPACE="$(mktemp -d "${TMPDIR:-/tmp}/toonforge-demo.XXXXXX")"
DEMO_PASSWORD="${DEMO_PASSWORD:-demo-password123}"
CLI=(python -m toonforge.cli.main --workspace "${WORKSPACE}" --json)

printf '%s\n' "${DEMO_PASSWORD}" | "${CLI[@]}" user register demo-user --password-stdin >/dev/null
"${CLI[@]}" series create 'Demo Show' >/dev/null
"${CLI[@]}" character add 'Demo Show' Chintu --alias 'चिंटू' >/dev/null
"${CLI[@]}" location add 'Demo Show' Park >/dev/null
"${CLI[@]}" prop add 'Demo Show' Ring >/dev/null
"${CLI[@]}" episode new 'Demo Show' 'Chintu and Park' > "${WORKSPACE}/episode-result.json"
EPISODE_ID="$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["episode"]["id"])' "${WORKSPACE}/episode-result.json")"
"${CLI[@]}" episode run 'Demo Show' "${EPISODE_ID}" > "${WORKSPACE}/run-result.json"
python - "${WORKSPACE}" <<'PY'
import json
import sys
from pathlib import Path

workspace = Path(sys.argv[1])
result = json.loads((workspace / "run-result.json").read_text(encoding="utf-8"))
assert result["status"] == "completed", result
assert result["stage"] == "final", result
final = result["outputs"]["final"]
print(f"Demo workspace: {workspace}")
print(f"Episode status: {result['status']} (stage={result['stage']})")
print(f"Final video: {final['video']}")
print(f"Provenance: {final['provenance']}")
PY
