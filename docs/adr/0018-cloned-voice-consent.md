# ADR 0018: Mandatory cloned-voice consent record

- Status: Accepted
- Date: 2026-12-27

## Context

Voice cloning has consent and licensing risks beyond ordinary text-to-speech. A Boolean alone does not provide an auditable record.

## Decision

A cloned `VoiceProfile` is valid only when `cloned=true`, `consent_flag=true`, and `consent_note` is non-empty. The domain model rejects invalid profiles, and the voice service repeats the check before persistence. Sample/reference assets retain their own provenance and license records.

## Consequences

Invalid cloning is refused rather than warned and saved. Future provider integrations must preserve consent through profiles, candidates, exports, and rerenders. Consent does not replace applicable legal or platform review.
