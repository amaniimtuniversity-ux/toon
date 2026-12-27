# Provider Integration Guide

## Capability contracts

Implement the relevant abstract interfaces in `toonforge.providers.base`: text, speech, voice design/catalog, image, video, music, sound effects, transcription, alignment, and embedding. A provider may implement only the capabilities it supports. Methods must not claim real generation when they return deterministic test media.

Register a `ProviderSpec` with the registry. Its metadata must declare capability, kind (`api`, `local`, or `mock`), version, resource requirements, license, rate limit, quality/cost tiers, supported languages, credential needs, and commercial permission. Restrict API keys to approved secret sources and never include them in specifications or logs.

## Selection

`ProviderResolver` explains feasibility using hardware, GPU/VRAM/RAM/disk, internet, preferences, and injected secret lookup. Disabled or infeasible providers cannot enter the fallback chain. `VoiceService.suggest_from_providers` uses this resolver for `voice_catalog`, tries feasible catalogs in order, and records the selected provider/fallback order in each candidate explanation. Mocks are a deterministic final fallback, never an accidental substitute for an explicitly requested real provider.

A provider preference names a capability and provider with an enabled flag. Preferences influence ordering; hardware and credential feasibility still apply. Explanations must state why each candidate was accepted or skipped.

## Reliability and provenance

Use injected retry/backoff, rate limiting, circuit breaking, timeouts, and call provenance. `ProviderRunner.execute` accepts optional `idempotency_key`, `asset_id`, and `input_hash`; explicit idempotent replay returns the prior successful value without invoking the provider again. Call records include attempt and fallback linkage, and credentials are redacted recursively and in error text. Cache keys must include stage, exact inputs, provider, model version, and effective parameters. Every generated media output requires source, model/version, parameters, timestamp, license, and asset checksum; the mock pipeline uses an unknown/verification-required license rather than claiming commercial rights.

## Plugins

A distribution may expose a `toonforge.providers` entry point returning an object with `register_providers(registry)` or a callable accepting the registry. Plugin failures are explicit; invalid plugins must not be silently ignored.

## Model lifecycle

Optional heavy dependencies must be imported lazily. ModelManager loads models on demand, enforces memory budgets, and calls each evicted model's `unload` method. Torch is not required for CLI startup or doctor on CPU-only systems.

## Adding a real provider later

1. Add a typed adapter and focused unit tests using fake transports.
2. Run the reusable provider contract suite against it.
3. Add resolver, reliability, provenance, licensing, and secret-source tests.
4. Keep deterministic mocks available for offline development.
5. Verify real credentials and outputs only through explicit opt-in manual tests.

Prompt 1 intentionally contains no real story/image/voice/video generation adapter or model weights.
