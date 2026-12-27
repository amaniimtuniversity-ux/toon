# Changelog

All notable changes to this project are documented in this file. The project does not yet use semantic-versioned public releases; version 0.1.0 identifies the initial foundation package.

## [Unreleased]

### Added

- Strict Prompt 1 audit and requirement evidence in `docs/AUDIT_PROMPT1.md`.
- Root contribution, conduct, security, and changelog documents.
- Architecture, security, vision, conventions, provider, licensing, and Series Memory documentation.
- Architecture decision records for tooling, configuration, plugins, animation, storage, pinning, and consent.

### Changed

- Foundation hardening and verification work is tracked requirement by requirement in the audit.

### Security

- Documented threat model, secret handling, untrusted-input boundaries, and private vulnerability reporting.

## [0.1.0] - 2026-12-27

### Added

- Python 3.10+ source package with validated domain models and typed interfaces.
- Local and multi-user accounts, Argon2id, expiring/revocable sessions, roles, encrypted vault, and isolated workspaces.
- Persistent versioned Series Memory, multilingual resolution, voices, effects, provenance, licensing, and safe series bundles.
- Provider contracts, deterministic mocks for every capability, registry/resolver, reliability controls, plugins, and model memory management.
- Persistent DAG jobs with checkpoints, resume, retry, cancellation, budgets, cache, and progress events.
- Hardware detection, layered configuration, offline doctor, schema export, CLI, FFmpeg audio/visual effects, and hosted bootstrap assets.
- Apache-2.0 license and deterministic mock-only episode pipeline.

The initial implementation does not include real story, image, voice, music, sound-effect, or video generation, model weights, a production web UI, or verified hosted execution.
