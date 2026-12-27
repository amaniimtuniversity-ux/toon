# ADR 0014: Explicit provider entry-point plugins

- Status: Accepted
- Date: 2026-12-27

## Context

Providers need an extension mechanism without introducing global mutable registry state or hiding invalid installations.

## Decision

Distributions may publish a `toonforge.providers` entry point. It must expose `register_providers(registry)` or be callable with the registry. Registration uses the injected `ProviderRegistry`; loading failures raise `ProviderError` with the entry-point name.

## Consequences

Plugins run in-process and have the trust of installed Python code; they are not sandboxed. Duplicate registration and invalid plugin shapes are tested. Real providers still implement capability contracts and licensing/provenance requirements.
