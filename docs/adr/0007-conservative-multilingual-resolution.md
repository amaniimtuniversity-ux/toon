# ADR 0007: conservative multilingual entity resolution

- Status: Accepted
- Date: 2026-12-27

## Context

Series Memory references occur in English, Hindi, Hinglish, Devanagari, and with typos or ambiguous aliases.

## Decision

Normalize Unicode, case, accents, and common Devanagari romanization; prefer exact aliases and use conservative fuzzy matching. Return explicit ambiguity or unknown-name results instead of guessing. Pin matched entity versions into `ResolvedContext`.

## Consequences

Common Hindi/Hinglish references work without a model download. The small romanizer is for matching, not publishing translations. Ambiguous input remains a clarification path for later prompts.
