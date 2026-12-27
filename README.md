# ToonForge foundation

ToonForge is an open-source, provider-agnostic AI cartoon studio foundation. This repository contains **Prompt 1 only**: validated domain models, accounts, persistent Series Memory, provider contracts and deterministic mocks, resumable jobs, environment detection, FFmpeg effects, a Typer/Rich CLI, and Colab/Kaggle bootstrap assets.

Real story, image, voice, and video generation is intentionally **not implemented** in this prompt. The mock episode produces deterministic test media; it is not a production AI generation result.

## Quick start

Python 3.10 or newer is required.

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -e '.[dev]'
toonforge doctor --no-internet
bash scripts/demo.sh
```

For a source-only invocation without installing the console script:

```bash
export PYTHONPATH=src             # Windows PowerShell: $env:PYTHONPATH="src"
python -m toonforge.cli.main --help
```

The workspace is selected with `--workspace`, `TOONFORGE_WORKSPACE`, or the default `~/.toonforge`. It can be a local folder, a Colab `/content` folder, a Drive mount, or a Kaggle `/kaggle/working` folder. Keep a persistent mount when state must survive an ephemeral runtime.

## CLI tour

```bash
# Register and save an encrypted local CLI session. The password is read, not echoed.
printf 'demo-password123\n' | toonforge --workspace ./demo-state user register demo-user --password-stdin

toonforge --workspace ./demo-state series create 'Demo Show'
toonforge --workspace ./demo-state character add 'Demo Show' Chintu --alias 'चिंटू'
toonforge --workspace ./demo-state location add 'Demo Show' Park
toonforge --workspace ./demo-state prop add 'Demo Show' Ring
toonforge --workspace ./demo-state resolve 'Chintu and Park' --series 'Demo Show'

toonforge --workspace ./demo-state episode new 'Demo Show' 'Chintu and Park' > episode.json
EPISODE_ID=$(python -c 'import json; print(json.load(open("episode.json"))["episode"]["id"])')
toonforge --workspace ./demo-state episode run 'Demo Show' "$EPISODE_ID"
# A later invocation resumes from the persisted checkpoints:
toonforge --workspace ./demo-state episode resume 'Demo Show' "$EPISODE_ID"

toonforge --workspace ./demo-state series export 'Demo Show' --output demo.toonseries
toonforge schema export --output schemas.json
```

Use `--json` before a command for machine-readable output. `series edit/history/diff/rollback` and `location`/`prop` add/list/show/edit/history/rollback commands expose the versioned Series Memory workflows. Voice cloning requires both `consent_flag` and a non-empty consent note in the domain/API layer.

## Colab and Kaggle

The bootstrap scripts use the repository's `src` directory, select the platform workspace by default, and can skip installation for offline environments with preinstalled dependencies:

```bash
TOONFORGE_OFFLINE=1 TOONFORGE_WORKSPACE=/content/toonforge bash scripts/bootstrap_colab.sh
TOONFORGE_OFFLINE=1 TOONFORGE_WORKSPACE=/kaggle/working/toonforge bash scripts/bootstrap_kaggle.sh
```

Omit `TOONFORGE_OFFLINE=1` to install the package with pip. Set `TOONFORGE_ROOT` when the scripts are not inside the repository checkout. The thin notebooks are `notebooks/colab_quickstart.ipynb` and `notebooks/kaggle_quickstart.ipynb`; they inspect the environment and do not download models or generate media.

## Architecture

| Area | Main modules |
| --- | --- |
| Domain and errors | `src/toonforge/core/` |
| Accounts, sessions, roles, vault | `src/toonforge/accounts/` |
| Relocatable storage, atomic writes, cache, provenance | `src/toonforge/storage/` |
| Series Memory, resolver, voices, bundles | `src/toonforge/library/` |
| Provider interfaces, mocks, registry, reliability | `src/toonforge/providers/` |
| DAG jobs and mock episode pipeline | `src/toonforge/jobs/` |
| Audio/visual effects | `src/toonforge/audio_fx/` |
| Hardware and doctor | `src/toonforge/env/` |
| Layered configuration and licensing | `src/toonforge/config/`, `src/toonforge/licensing/` |
| CLI and plugin boundary | `src/toonforge/cli/`, `src/toonforge/plugins/` |

Series Memory uses atomic JSON records. Accounts use SQLite with Argon2id password hashes and hashed session tokens. Provider secrets and the CLI session envelope use AES-GCM with HKDF-derived keys. Bundle imports validate manifests, checksums, paths, and asset digests and never execute bundle code.

## Verification

From the repository root:

```bash
black --check src tests scripts
ruff check src tests scripts
PYTHONPATH=src mypy src scripts
PYTHONPATH=src lint-imports
PYTHONPATH=src pytest -q
PYTHONPATH=src pytest --cov=toonforge --cov-branch --cov-report=term --cov-fail-under=85 -q
PYTHONPATH=src python -W error -m pytest -q
PYTHONPATH=src python -m toonforge.cli.main doctor --no-internet
bash scripts/verify.sh
bash scripts/demo.sh
```

Measured on the Linux verification environment on 2026-12-27:

- **181 tests passed** in 43.44 s; warnings-as-errors run: **181 passed** in 45.27 s.
- Branch coverage: **92.37%**, above the required 85%.
- Black, Ruff, strict mypy (77 source files), and import-linter all passed.
- `--help`: median **0.218553 s**, maximum **0.244186 s** over five fresh processes.
- `doctor --no-internet` passed with torch deliberately blocked; warnings describe the CPU-only, low-memory, offline environment rather than hiding them.
- A built wheel contained the YAML profiles and loaded `LITE` from a separate installation.
- The demo completed at stage `final` and wrote `render/final.mp4` plus `provenance/final.json`.

See [docs/VERIFICATION.md](docs/VERIFICATION.md) for exact output and commands, [docs/CONTEXT.md](docs/CONTEXT.md) for the architecture handoff, and [docs/PROGRESS.md](docs/PROGRESS.md) Section 8 for the next-assistant handoff.

## Security and licensing

Project code is Apache-2.0; see [LICENSE](LICENSE) and [docs/LICENSING.md](docs/LICENSING.md). No model weights are included or ignored into the project. Default commercial-safe licensing blocks unknown, unverified, non-commercial, ND, and share-alike records pending review. Provider/model terms still require human verification. Voice cloning requires explicit consent and a note. Secrets are redacted from provider logs, and plaintext passwords are never logged.

## Limitations and next prompts

- Mock providers are deterministic test doubles, not real AI models or creative-generation guarantees.
- The local master key is not an OS keystore or hardware-backed secret; a copied workspace can copy that key.
- Local checkpointing does not guarantee exactly-once external side effects.
- Windows, macOS, physical NVIDIA hardware, and hosted Colab/Kaggle execution still need platform-specific verification; Linux tests and offline bootstrap checks do not prove those environments.
- The Devanagari romanizer is intentionally small and is for matching, not translation.
- Real provider adapters, production generation stages, a web UI, and hosted multi-tenant deployment belong to later prompts.

Architecture decisions are recorded in [docs/adr/](docs/adr/).
