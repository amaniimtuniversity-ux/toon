# ADR 0009: safe bundles, provenance, and licensing

- Status: Accepted
- Date: 2026-12-27

## Context

Series bundles contain data and asset references but must not execute code or escape the destination.

## Decision

Use `.toonseries` ZIP manifests with SHA-256 checksums, strict relative paths, no symlinks, and no executable bundle content. Preserve provider/model/license records with assets. Default commercial policy blocks unknown and non-commercial licenses.

## Consequences

Imports validate data before persistence and never import Python or other executable payloads. License identifiers are policy hints, not legal advice; contributors must verify third-party and model terms before commercial use.
