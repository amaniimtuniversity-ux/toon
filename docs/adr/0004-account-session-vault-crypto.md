# ADR 0004: account, session, and vault cryptography

- Status: Accepted
- Date: 2026-12-27

## Context

Accounts need password verification, revocable sessions, lockout, and encrypted provider secrets without logging credentials.

## Decision

Use Argon2id password hashes, random bearer tokens with SHA-256 hashes in SQLite, expiring/revocable sessions, and per-user AES-GCM vault keys derived with HKDF from a workspace master key. The CLI session file is separately AES-GCM encrypted and atomically written with restrictive permissions where the OS supports it.

## Consequences

Raw tokens and passwords are not stored in SQLite or the session envelope. The workspace master key is a local security boundary, not a hardware-backed keystore; a copied workspace can copy that key. Production deployments should move key management to an OS keystore or managed secret service.
