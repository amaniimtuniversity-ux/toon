# ADR 0017: Frozen episode versions with explicit latest re-resolution

- Status: Accepted
- Date: 2026-12-27

## Context

Silent reuse of newly edited entities would make rerenders irreproducible; forcing every rerender to an old version would also prevent intentional updates.

## Decision

An episode stores its resolved context and entity-version mapping. Normal run/resume uses those pinned versions. An explicit `use_latest` operation re-resolves current Series Memory, records the new mapping, and treats the result as a new render context rather than silently overwriting history.

## Consequences

Tests must prove old pinned rerender and latest re-render behavior for characters, voices, presets, locations/props, and continuity as applicable. CLI and API options must use the same semantics.
