# ADR 0002: deterministic mocks for Prompt 1

- Status: Accepted
- Date: 2026-12-27

## Context

Prompt 1 requires executable provider and episode integration tests without implementing real generation.

## Decision

Register deterministic mock adapters for every capability. Mocks produce schema-shaped JSON, PNG, WAV, MP4, transcript, alignment, and embedding values. They are test doubles, not production AI providers.

## Consequences

The full episode can run offline and repeatedly. Real providers must be added in later prompts behind the same capability interfaces. Mock output must not be represented as generated creative work.
