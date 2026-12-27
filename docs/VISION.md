# ToonForge Vision

## Purpose

ToonForge is an open-source, provider-agnostic foundation for building consistent, multilingual animated series. It is intended to make character identity, story context, assets, licenses, credentials, and processing state explicit and inspectable rather than hiding them inside a single generation run.

The long-term goal is a production-oriented studio in which a creator can move from a series bible to characters, voices, episodes, rendered artifacts, and reusable provenance. A later prompt may add real providers or interfaces; this repository currently provides only deterministic mocks and test media.

## Design principles

1. **Consistency is persistent state.** Series bibles, entities, versions, pinned references, and continuity survive individual jobs.
2. **Providers are replaceable.** REST, local, and paid providers implement the same capability contracts and can be selected from measured hardware, preferences, connectivity, and credentials.
3. **Runs are resumable.** Durable checkpoints and content-derived cache keys prevent avoidable repeated work and permit cancellation and continuation.
4. **Security is a feature.** User isolation, encrypted secrets, consent for cloned voices, safe archives, path containment, provenance, and licensing checks are mandatory.
5. **Multilingual by design.** English, Hindi, Hinglish, aliases, typographical variation, and ambiguous references are handled conservatively.
6. **Evidence over claims.** Tests, commands, measured resource use, and explicit limitations are required before describing a capability as complete.

## Scope of Prompt 1

Prompt 1 establishes domain contracts, accounts, persistent Series Memory, provider interfaces and mocks, jobs, storage, configuration, effects, CLI, bootstrap assets, tests, and documentation. It does not authorize real story, image, voice, music, sound-effect, or video generation, model weights, or claims of hosted execution.

## Roadmap direction

Subsequent work should first add real provider adapters and validated generation pipelines behind the existing contracts, then optional UI/server experiences, and finally platform-specific deployment and performance validation. Real integrations must retain deterministic tests, explicit opt-in credentials, license review, provenance, and resumability.
