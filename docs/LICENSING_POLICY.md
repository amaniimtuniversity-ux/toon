# Third-Party Licensing and Model Policy

## Scope

This policy covers source dependencies, provider implementations, generated or downloaded assets, model cards, sound effects, music, voices, images, and video. The repository itself is Apache-2.0. A permissive source license does not grant rights to a third-party model or asset.

## Required record

Every generated or downloaded asset must have a `ProvenanceRecord` and a `LicenseRecord` containing at least the identifier, name, commercial permission, attribution requirement, share-alike obligation, verification state, source URL where available, and notes. Unknown terms are not silently treated as commercial-safe.

## Policy modes

- `personal`: review is encouraged but local personal use may proceed with an explicit warning.
- `commercial-safe`: commercial output requires an allowed, verified record. Unknown, unverified, NC, ND, and share-alike or otherwise incompatible terms block output; attribution-bearing but verified permissive records require an explicit attribution review.
- `permissive-research`: research use is separated from publication or commercial use. NC and unknown terms still block commercial output.

`allow`, `warn`, and `block` decisions are deterministic and recorded with the asset. CC BY and CC BY-SA require attribution and, for CC BY-SA, share-alike handling. CC0 and public-domain records still require source verification. The catalog includes generic OpenRAIL, OpenRAIL-M, and OpenRAIL-Com+ records plus CC BY-ND and CC BY-NC-ND categories. These records are conservative review records, not assertions that every variant permits a use. OpenRAIL and other model licenses require review of their exact use restrictions, output restrictions, and attribution duties; no generic OpenRAIL identifier is assumed to permit every use. In `commercial-safe` mode, an unverified model record blocks commercial output.

## Model and weight policy

Prompt 1 includes no model weights. A later real-provider prompt must record the model identifier/version, license source and retrieval date, acceptable use, redistribution rights, output rights, commercial restrictions, and whether weights are downloaded or hosted remotely. Do not commit weights, checkpoints, LoRAs, voice clones, or provider credentials.

## Assets and voices

SFX, music, reference images, sample audio, and cloned voices need their own provenance. Permission to use a voice does not imply permission to clone it. Cloning additionally requires explicit consent and a consent note. Music and SFX libraries must preserve license and source metadata through effects, bundles, and exports.

## Verification process

1. Obtain terms from the original provider or authoritative license text, not a search summary alone.
2. Record exact identifier, URL, retrieval date, verifier, and any ambiguity.
3. Map obligations to personal, research, and commercial modes.
4. Attach the record to every derived asset and bundle.
5. Re-check when provider terms or asset sources change.

This document is policy guidance, not legal advice.
