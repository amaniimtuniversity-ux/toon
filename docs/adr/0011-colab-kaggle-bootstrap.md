# ADR 0011: ephemeral Colab and Kaggle bootstrap

- Status: Accepted
- Date: 2026-12-27

## Context

Colab and Kaggle provide different writable roots and may be offline or ephemeral.

## Decision

Provide shell bootstrap scripts and thin Python notebooks. Scripts select `/content` or `/kaggle/working` defaults, honor an explicit `TOONFORGE_WORKSPACE`, use `src` on `PYTHONPATH`, and support an offline mode that skips dependency installation. Notebooks contain no model downloads or real generation calls.

## Consequences

State is resumable only while the selected workspace survives. Drive or another persistent mount must be explicitly selected for durable Colab state. Bootstrap scripts are syntax/notebook tested locally; actual hosted execution remains a platform verification step.
