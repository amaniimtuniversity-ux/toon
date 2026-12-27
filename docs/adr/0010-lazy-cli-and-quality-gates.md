# ADR 0010: lazy CLI and reproducible quality gates

- Status: Accepted
- Date: 2026-12-27

## Context

The CLI must start quickly and `doctor` must work without PyTorch installed.

## Decision

Keep heavy infrastructure imports inside command handlers, use Typer/Rich for the CLI, and enforce Black, Ruff, strict mypy, import-linter, and branch coverage of at least 85% in CI. Measure `--help` startup separately from test duration.

## Consequences

CPU-only and offline diagnostics do not require torch. The CLI presentation module is excluded from coverage because it is exercised through subprocess/smoke tests; core packages remain covered. Platform-specific Windows/macOS behavior must be verified on those platforms rather than inferred from Linux tests.
