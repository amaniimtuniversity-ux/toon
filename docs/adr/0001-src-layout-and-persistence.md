# ADR 0001: src layout and inspectable persistence

- Status: Accepted
- Date: 2026-12-27

## Context

The foundation needs to be importable as a package, easy to inspect, and usable in ephemeral Colab/Kaggle workspaces.

## Decision

Use a `src/toonforge` package with JSON records for Series Memory and SQLite for accounts. Write persistent JSON through atomic replace operations. Keep IDs, rather than display names, in paths.

## Consequences

Records are portable and debuggable without a database server. SQLite is not used for Series Memory, avoiding a second persistence format. Workspace relocation must not embed absolute paths in records.
