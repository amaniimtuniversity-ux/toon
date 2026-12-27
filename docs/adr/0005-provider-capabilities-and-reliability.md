# ADR 0005: capability providers and injected reliability

- Status: Accepted
- Date: 2026-12-27

## Context

Different generation tasks have different method signatures and deployment requirements.

## Decision

Define abstract capability interfaces, register providers by capability, resolve feasible fallback chains from hardware/network/secrets, and use injected token buckets, circuit breakers, retry policies, timeouts, and call logs. Support provider entry points under `toonforge.providers`.

## Consequences

New providers can be added without changing the job engine. Reliability state is instance-scoped rather than global mutable state. Provider errors and metadata are redacted before logging.
