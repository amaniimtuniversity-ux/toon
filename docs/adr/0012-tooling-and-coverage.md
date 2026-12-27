# ADR 0012: Reproducible tooling and per-package coverage

- Status: Accepted
- Date: 2026-12-27

## Context

A green aggregate test run can hide uncovered modules and local/static checks can drift across contributors and CI.

## Decision

Use Python 3.10+, Black, Ruff, strict mypy, import-linter, branch coverage, and a Linux/Windows CI matrix. Enforce at least 85% branch coverage for every named package rather than relying only on an aggregate total. CLI behavior must also have real command tests.

## Consequences

Tests and static checks are required gates. Coverage exclusions require an explicit security or presentation justification and cannot conceal core implementation gaps. Platform-specific checks remain separately identified when CI cannot run them.
