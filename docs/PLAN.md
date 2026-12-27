# ToonForge Prompt 1 plan

Status date: 2026-12-27  
Scope: foundation only. ToonForge is a provider-agnostic AI cartoon studio foundation; this prompt does **not** implement real story, image, voice, or video generation.

## Goals

1. Provide validated domain models and a relocatable workspace for local Windows/Linux/macOS and Colab/Kaggle workspaces.
2. Provide solo and multi-user accounts, Argon2id password hashes, expiring sessions, lockout, project roles, and per-user encrypted provider secrets.
3. Provide persistent Series Memory with versions, continuity, voices, effects, multilingual entity resolution, and safe `.toonseries` bundles.
4. Provide capability provider interfaces, deterministic mocks, registry/resolver/fallback, retry/rate-limit/circuit-breaking, and plugin entry points.
5. Provide persistent DAG jobs with atomic checkpoints, item-level recovery, cancellation, retry/backoff, time budgets, caching, and progress events.
6. Provide hardware detection, layered configuration, secret redaction, licensing policy, FFmpeg audio/visual compilers, schema export, and a lazy Typer/Rich CLI.
7. Provide Colab/Kaggle bootstrap scripts, thin notebooks, CI, and handoff documentation.

## Non-goals for Prompt 1

- No production model weights or real generation provider credentials are required or committed.
- Mock media is deterministic test media, not a claim of AI generation quality.
- A web UI, hosted multi-tenant service, and production model orchestration belong to later prompts.

## Implementation order

- [x] Domain model, errors, paths, atomic storage, and workspace layout.
- [x] Accounts, sessions, lockout, roles, vault, and encrypted CLI session persistence.
- [x] Series Memory repository, entity resolution, voices, effects, bundles, and provenance.
- [x] Provider contracts, mocks, registry, resolver, reliability primitives, and entry points.
- [x] DAG engine, checkpoints, retry/cancellation/time-budget behavior, and mock episode pipeline.
- [x] Hardware/environment detection, configuration, licensing, FFmpeg effects, and CLI.
- [x] Unit, contract, security, real-FFmpeg, and full mock-episode integration tests.
- [x] Finish bootstrap scripts, notebooks, CI, ADRs, and handoff artifacts.
- [x] Run the complete verification gate and record the measured CLI results.

Final foundation checkpoint: local verification is green. Hosted Colab/Kaggle and physical Windows/macOS/NVIDIA verification remain explicitly platform-specific follow-up items.

## Verification commands

From the repository root:

```bash
PYTHONPATH=src pytest -q
PYTHONPATH=src pytest --cov=toonforge --cov-branch --cov-report=term --cov-fail-under=85 -q
black --check src tests
ruff check src tests
PYTHONPATH=src mypy src
PYTHONPATH=src lint-imports
PYTHONPATH=src python -m toonforge.cli.main doctor --no-internet
```

The final handoff must distinguish measured results from unrun platform-specific checks.
