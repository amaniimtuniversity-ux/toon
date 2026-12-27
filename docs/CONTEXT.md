# ToonForge context for future assistants

Last updated: 2026-12-27. This file is a self-contained handoff; read it together with `docs/PROGRESS.md`, `docs/VERIFICATION.md`, and `docs/AUDIT_PROMPT1.md`.

## 1. What this repository is

ToonForge is the **Prompt 1 foundation** of an open-source, provider-agnostic AI cartoon studio. It contains validated domain models, accounts, persistent Series Memory, provider interfaces and deterministic mocks, resumable jobs, hardware/environment detection, FFmpeg effects, a CLI, Colab/Kaggle bootstrap assets, CI/release skeletons, tests, and documentation.

It does **not** include real story, image, voice, music, SFX, or video generation. `MockProvider` and `MockEpisodePipeline` are deterministic test doubles. Their output is test media, not real AI-generated creative work. No model weights or production provider credentials are included.

## 2. Start here

From `/home/user/toonforge` (or the repository root on another machine):

```bash
PYTHONPATH=src pytest -q
PYTHONPATH=src pytest --cov=toonforge --cov-branch --cov-report=term --cov-fail-under=85 -q
coverage json -o /tmp/toonforge-coverage.json
python scripts/check_coverage.py /tmp/toonforge-coverage.json
black --check src tests scripts
ruff check src tests scripts
PYTHONPATH=src mypy src scripts
PYTHONPATH=src lint-imports
PYTHONPATH=src python -m toonforge.cli.main doctor --no-internet
bash scripts/demo.sh
```

`scripts/verify.sh` runs the local quality gate. `scripts/demo.sh` creates a temporary local workspace and runs a complete mock episode without printing the demo password. Use `docs/HOSTED_RUNTIMES.md` for the manual hosted checklist; do not infer hosted success from these local commands.

## 3. Repository conventions

- Python 3.10+, `from __future__ import annotations`, four-space indentation, UTF-8, Black at 100 characters.
- Ruff E/F/I/B/UP/SIM with the explicit `pyproject.toml` exceptions; strict mypy for source and scripts.
- Public source definitions have type annotations and docstrings; `tests/unit/test_public_api.py` checks this mechanically.
- Import-linter enforces CLI → plugins → jobs → library → providers → audio_fx → accounts → storage → licensing → env → config → core. Dependency injection belongs at composition boundaries.
- Domain objects are Pydantic v2 models with unknown fields forbidden. IDs are opaque; never use display names as storage paths.
- Persistent JSON and binary artifacts use atomic writes. SQLite connections are closed deterministically. Bundle content is data only and is never executed.
- Tests use temporary directories and injected clocks, randomness, hardware, secrets, and I/O. Preserve adversarial path, consent, archive, provider-output, and mid-run resume coverage.
- Do not suppress warnings, lower the 85% coverage requirement, restore source omissions, or hide modules to make a gate pass.

## 4. Module map and important APIs

- `src/toonforge/core/models.py`: Pydantic contracts (`Series`, `Character`, `Location`, `Prop`, `VoiceProfile`, `EffectPreset`, `Episode`, `Job`, provider/effect/license models). `core/errors.py` defines stable domain exceptions. `core/paths.py` provides relative-path and root-containment checks.
- `src/toonforge/storage/workspace.py`: `Workspace` owns a relocatable root, UUID user directories, series directories, and episode directories. `storage/atomic.py` provides atomic byte/text/JSON writes. `storage/provenance.py` provides `AssetStore`, including deterministic asset-ID replay and checksum verification. `storage/bundle.py` provides validated ZIP primitives; `storage/cache.py` provides content-addressed caching.
- `src/toonforge/accounts/service.py`: `AccountService` implements registration, Argon2id verification, login lockout, sessions, logout, password changes, project roles, and deletion/export. `accounts/session_store.py` encrypts the CLI session envelope. `accounts/vault.py` implements per-user AES-GCM provider-secret storage with HKDF-derived keys. `accounts/storage.py` is the injectable SQLite backend.
- `src/toonforge/library/repository.py`: `LibraryRepository` persists series, characters, locations, props, voices, presets, continuity, episodes, and assets. Mutable creative entities have immutable version snapshots and diff/rollback APIs. `library/resolver.py` provides conservative English/Hindi/Hinglish/Devanagari/typo/ambiguity resolution. `library/voices.py` provides provider-aware recommendations, audition/rejection/selection, and consent-checked cloning. `library/media.py` provides SFX/music libraries. `library/bundle.py` provides `.toonseries` export/import.
- `src/toonforge/providers/base.py`: abstract capability interfaces. `providers/mock.py` registers deterministic mocks for every `Capability`. `providers/registry.py` handles registration and `toonforge.providers` entry points. `providers/resolver.py` ranks feasible providers using hardware, preferences, internet, and injected secrets. `providers/reliability.py` implements retry/backoff, token buckets, circuit breakers, timeouts, opt-in idempotent replay, redacted call provenance, and model memory management. `providers/contract.py` is the reusable provider contract suite for mocks and future adapters.
- `src/toonforge/observability/metrics.py`: instance-scoped counters, gauges, and redacted trace snapshots attached to an `EventBus`; there is no process-global mutable registry.
- `src/toonforge/jobs/pipeline.py`: validated DAG `Stage`/`Pipeline`. `jobs/engine.py`: persistent job execution, stage/item checkpoints, resume, retry, cancellation, time budgets, cache identity, and progress events. `jobs/episode.py`: deterministic seven-stage mock episode (`script`, `storyboard`, `voices`, `visuals`, `animation`, `edit`, `final`) with generated-asset provenance.
- `src/toonforge/audio_fx/`: validated audio/visual effect chains, built-in presets, natural-language parsing, FFmpeg compilation, and application. `core/ffmpeg.py` finds system FFmpeg or `imageio-ffmpeg` and invokes it without a shell.
- `src/toonforge/env/`: hardware/Colab/Kaggle/other-cloud detection and actionable doctor checks. Torch is imported lazily and is not required.
- `src/toonforge/config/`: layered defaults, YAML profiles, environment/dotenv overrides, validation, and secret redaction. YAML is available in repository `config/` and as package data under `src/toonforge/config/`.
- `src/toonforge/licensing/policy.py`: deterministic allow/warn/block policy, including OpenRAIL variants and conservative commercial-safe blocks.
- `src/toonforge/cli/main.py`: Typer/Rich commands with lazy infrastructure imports. `src/toonforge/plugins/__init__.py` is the plugin boundary.

## 5. Persistence, provenance, and security invariants

- A workspace root is caller-selected. User paths use UUIDs, never display names. Relative paths reject absolute paths, drive/rooted paths, backslash traversal, parent components, empty/dot components, and symlink escapes.
- Series Memory is JSON written atomically. Accounts are SQLite with foreign keys and closed connections. Job state and checkpoints live under the episode directory so a moved workspace can resume.
- SQLite stores SHA-256 session token hashes, not raw bearer tokens. The CLI `.session` file is AES-GCM encrypted. Provider secrets are encrypted per user. Passwords and secrets must not be logged.
- Every generated media asset gets an `Asset` with provider/model/version, prompt/seed/parameters, timestamp, SHA-256 digest, and license record. Mock outputs use unknown/verification-required licensing rather than claiming commercial rights. Replaying a checkpoint reuses deterministic asset IDs.
- Voice cloning requires `cloned=true`, `consent_flag=true`, and a non-empty consent note.
- Effect parameters are validated/clamped before FFmpeg compilation. FFmpeg is invoked with argument arrays, never a shell.
- `.toonseries` imports validate archive paths, duplicate members, size limits, symlink entries, manifest checksums, payload records, cross-series IDs, and asset digests before writing.
- In `commercial-safe` mode, unknown, unverified, NC/ND, and share-alike records block commercial output; verified attribution-bearing permissive records require attribution review.

## 6. Verified local state

The latest full local gate on 2026-12-27 reported:

- **181 passed** in the coverage run; **181 passed** with warnings treated as errors.
- **92.37%** aggregate branch coverage with no CLI/plugin source omissions; every required package passed the per-package gate (CLI 85.16%, library 89.97%, storage 95.28%).
- Black, Ruff, strict mypy (77 source files), and import-linter (69 files/194 dependencies) passed.
- Five fresh CLI `--help` processes had median `0.218553s` and maximum `0.244186s`.
- `doctor --no-internet` exited 0 with seven checks; JSON output was also validated.
- Offline bootstrap/notebook tests passed (**7 tests**); shell syntax checks passed.
- The demo completed at `final` and wrote `render/final.mp4` plus structured `provenance/final.json`.
- The integration suite includes a real CLI subprocess kill at animation, checkpoint validation, resume to final, and a second episode reusing characters, voice, and effect preset without duplicate assets.

Exact raw commands and outputs are in `docs/VERIFICATION.md` and the `/tmp/toonforge-final-*.log` files from the verification workspace.

## 7. Extension instructions

### Add a provider

1. Implement only the required abstract interfaces in `providers/base.py`; register a complete `ProviderSpec` with capabilities, kind, version, resources, license, rate/quality/cost metadata, languages, and credential needs.
2. Keep heavy imports lazy. Inject transports, clocks, secret lookup, and hardware so tests do not need network or physical hardware.
3. Register through `ProviderRegistry` or a `toonforge.providers` entry point. Run `tests/contract/test_provider_contract.py` using `ProviderContractSuite`.
4. Add resolver preference/feasibility, reliability, redaction, idempotency, provenance, and licensing tests. Real credentials and outputs require explicit opt-in manual tests.
5. Never make mocks silently substitute for an explicitly requested real provider.

### Add a job stage

1. Declare a `Stage` with unique name, inputs, outputs, provider/model version/parameters, and dependencies in a `Pipeline`.
2. Use `StageContext` for controls, progress, checkpoints, and episode-scoped JSON writes. Do not bypass checkpoint or cancellation checks.
3. Persist every generated media asset through `AssetStore` with provenance/license metadata and deterministic replay IDs.
4. Add DAG, checkpoint, cancellation, timeout, cache-identity, and real subprocess resume tests. Preserve frozen `ResolvedContext` pinning unless `--use-latest` is explicit.

### Add an effect

1. Add the typed effect model/validator and safe limits; compile to an FFmpeg argument array, never a shell string.
2. Add built-in/user preset versioning as appropriate and validate natural-language output with strict schema/clamping.
3. Test every effect with real FFmpeg where applicable, including duration, PCM peak/loudness, malformed parameters, and visual edge cases. ffprobe-specific behavior requires a host with ffprobe; the current fallback is disclosed.

### Add a platform runtime

Use `EnvironmentDetector` and the bootstrap secret-source adapters. Select a writable persistent workspace explicitly, load secrets only from approved sources, run doctor, and record actual platform output in `docs/HOSTED_RUNTIMES.md`/`docs/VERIFICATION.md`. Do not claim Windows, macOS, NVIDIA, Colab, Kaggle, Drive, or hosted secret verification from local mocks.

## 8. ADR index

- `0001-src-layout-and-persistence.md`: src layout and inspectable persistence.
- `0002-deterministic-mocks.md`: deterministic mocks instead of real generation in Prompt 1.
- `0003-relocatable-user-workspaces.md`: relocatable UUID-scoped workspaces.
- `0004-account-session-vault-crypto.md`: Argon2id, hashed sessions, AES-GCM vault/session encryption.
- `0005-provider-capabilities-and-reliability.md`: capability interfaces and injected reliability.
- `0006-persistent-dag-jobs.md`: persistent DAG checkpoints and resume.
- `0007-conservative-multilingual-resolution.md`: conservative multilingual matching.
- `0008-effects-and-ffmpeg.md`: validated effects and FFmpeg fallback.
- `0009-bundles-provenance-licensing.md`: safe bundles, provenance, and licensing.
- `0010-lazy-cli-and-quality-gates.md`: lazy CLI and reproducible quality gates.
- `0011-colab-kaggle-bootstrap.md`: ephemeral environment bootstrap.
- `0012-tooling-and-coverage.md`: formatting, typing, linting, and coverage gates.
- `0013-layered-configuration.md`: defaults/profile/YAML/environment/CLI precedence.
- `0014-provider-plugin-mechanism.md`: entry-point provider registration.
- `0015-deterministic-animation-direction.md`: deterministic mock animation direction.
- `0016-account-storage-and-hosted-secrets.md`: pluggable account storage and hosted secret adapters.
- `0017-episode-version-pinning.md`: frozen episode contexts and explicit latest resolution.
- `0018-cloned-voice-consent.md`: cloned-voice consent requirements.

## 9. Limitations and platform qualification

- No real generation providers or model weights are present by design.
- The workspace master key is a local file/environment secret, not an OS keystore or hardware-backed key. Copying a workspace copies that security boundary.
- Local checkpoints do not guarantee exactly-once external side effects; provider idempotent replay is opt-in and process-local.
- Tests ran on Linux with Python 3.13.18 and imageio-ffmpeg. Windows 10/11, macOS, physical NVIDIA GPUs, hosted Colab/Kaggle, Drive, and hosted secret retrieval have not been physically verified.
- The small Devanagari romanizer is for entity matching, not publishing translations.
- Hosted GitHub Actions CI and release publishing are configured but were not executed locally.

## 10. Instructions for the next assistant

1. Read `docs/PROGRESS.md` Section 8 and `NEXT PROMPT PREREQUISITES`, plus `docs/VERIFICATION.md`, before changing code.
2. Preserve the mock-only scope until a later prompt explicitly adds real providers.
3. Run the full gate after edits; do not suppress warnings, lower coverage, restore omissions, or omit modules to make failures disappear.
4. Add tests for new public behavior, especially adversarial paths, consent, bundle integrity, provider provenance, and mid-run resume.
5. Keep `docs/CONTEXT.md`, `docs/PROGRESS.md`, `docs/AUDIT_PROMPT1.md`, ADRs, and verification results current.
6. Treat hosted/platform-specific claims as unverified until actually run on those platforms.
