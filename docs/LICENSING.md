# Licensing and provenance policy

## Project license

ToonForge project code is distributed under the Apache License 2.0. The full text is in `LICENSE`. No model weights, checkpoints, or third-party model binaries are included in this foundation repository.

## Runtime dependency policy

The following licenses are recorded as a starting review aid; maintainers must inspect the exact installed package metadata and license files before redistribution or commercial use.

| Dependency | Expected license |
| --- | --- |
| Pydantic | MIT |
| PyYAML | MIT |
| Typer | MIT |
| Rich | MIT |
| psutil | BSD-3-Clause |
| argon2-cffi | MIT |
| cryptography | Apache-2.0 OR BSD-3-Clause |
| rapidfuzz | MIT |
| Pillow | MIT-CMU |
| imageio-ffmpeg | MIT |

Development tools and optional provider SDKs have their own terms. A dependency's presence does not grant permission to redistribute a model, dataset, voice, or generated output under a different license.

## Default commercial policy

`toonforge.licensing.policy.PolicyEngine` evaluates license records and provider metadata. In `commercial-safe` mode, unknown, unverified, custom non-commercial, NC/ND, and share-alike records are blocked for commercial output. Verified attribution-bearing permissive records require an explicit attribution review. Unknown terms must be verified rather than assumed safe.

This is an engineering policy, not legal advice. Providers, models, datasets, voices, and outputs need separate provenance and license review.

## Required records

Every persisted asset should retain:

- provider and model identifiers/versions;
- source and generation timestamp;
- prompt or input reference where appropriate;
- seed and relevant parameters;
- SHA-256 content digest;
- license identifier, verification state, attribution/share-alike terms, and source URL where available.

`AssetStore` writes an asset sidecar and `SeriesBundleService` carries asset bytes and provenance into `.toonseries` bundles. Bundle import validates checksums and never executes bundle code.

## Voice consent

A voice profile with `cloned=true` is invalid unless `consent_flag=true` and a non-empty `consent_note` are present. The note should identify the consenting person, scope, date, and permitted uses in application workflows. Mock voices are not real cloned voices.

## Secrets

Passwords, provider API keys, tokens, and session bearer values must not be committed or logged in plaintext. Use the per-user encrypted vault and keep `TOONFORGE_MASTER_KEY` or the workspace master key outside source control. Redaction is a defense in depth measure, not permission to log sensitive data.
