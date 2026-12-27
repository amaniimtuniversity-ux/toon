# ADR 0016: Injectable account storage and hosted secret sources

- Status: Accepted
- Date: 2026-12-27

## Context

SQLite is suitable for the local foundation, but tests and future deployments need explicit storage and hosted secret boundaries. Hard-coded hosted APIs would make offline testing impossible.

## Decision

Define account storage behind a protocol with a SQLite implementation and versioned migration tests. Define secret-source adapters for environment, dotenv, Colab userdata, and Kaggle secrets. Select adapters only through explicit environment detection and dependency injection.

## Consequences

Account behavior remains framework-neutral and hosted credentials are never printed or committed. Fake adapters support offline tests. Production hosted secret retrieval still requires platform-specific verification.
