# Series Memory Contract

## Purpose

Series Memory is the durable, versioned source of truth for a production's creative context. It lives beneath a user's workspace and is independent of any particular job or provider.

## Stored entities

- **Series:** bible, logline, genre, audience, languages, tone, visual style, rating, and recurring rules.
- **Characters:** aliases, role, age/gender, languages, traits, catchphrases, visual description, references, consistency slots, outfits, and linked voice.
- **Locations and props:** names, aliases, descriptions, references, and versions.
- **Voices:** provider/model/voice identity, languages, descriptors, consent state, sample audio, and optional default effect chain.
- **Effects:** ordered audio or visual chains and versioned user presets; built-ins remain identifiable.
- **Libraries:** SFX and music assets with provenance and license records.
- **Continuity and episodes:** summaries, events, relationships, running gags, frozen contexts, entity versions, and job state.

## Versions and pinning

Every mutable creative entity has a monotonic version, changelog, and immutable snapshot. History, diff, and rollback are explicit operations. An episode resolves and freezes a `ResolvedContext` plus entity-version mapping. A later re-render of that episode uses those pinned versions unless the operator explicitly requests `--use-latest`; latest mode resolves again and records the new versions. This prevents silent creative drift.

## Resolution

Resolution accepts exact IDs/names, normalized aliases, conservative multilingual matching, and bounded fuzzy matching. Unknown references produce an error. Ambiguous references require clarification rather than an arbitrary choice. Hindi and Hinglish matching may use deterministic romanization, but it is not a translation service.

## Frozen context and continuity

A job receives the resolved context through its declared inputs or repository state. It cannot silently mutate pinned creative definitions. Completion updates continuity with episode events, relationships, and running gags. Subsequent episodes can reuse the same characters, voices, presets, libraries, and continuity through explicit resolution.

## Portability

`.toonseries` bundles contain data only: manifests, records, assets, provenance, and checksums. Imports reject traversal, absolute/rooted paths, symlinks, duplicates, oversized members, corrupt checksums, and cross-series identity conflicts before writing. Bundle content is never executed.

## Prompt-to-episode contract

1. `user register` creates or selects the current local account and saves an encrypted session.
2. `series create` stores a bible; `character`, `location`, and `prop` commands store versioned entities.
3. `voice suggest` resolves feasible `voice_catalog` providers using hardware, current-user secrets, and ordered preferences, then ranks candidates deterministically. `voice choose --effect-preset` links an auditioned voice to a validated preset.
4. `resolve "<prompt>" --series S` performs exact/alias/fuzzy multilingual resolution. Unknown or ambiguous input returns `needs_clarification`; it never guesses.
5. `episode new` freezes a `ResolvedContext` and entity-version mapping. `run`/`resume` execute declared DAG stages with persistent checkpoints. `--use-latest` is the explicit exception that resolves and records new versions.
6. The mock pipeline runs `script → storyboard → voices → visuals → animation → edit → final`. It writes media manifests and asset provenance, then adds one continuity entry per completed episode. Repeating a completed run reuses checkpoints and deterministic asset IDs rather than duplicating assets.
7. `series export` produces a data-only `.toonseries` bundle containing records, assets, provenance, manifests, and checksums. Import validates the complete payload before writing.

## Mock scope

The current pipeline demonstrates this contract with deterministic mock outputs. Generated mock media is registered with an `unknown`/verification-required license record so it is not silently treated as commercial-safe. No real story, image, voice, music, SFX, or video generation is implied.
