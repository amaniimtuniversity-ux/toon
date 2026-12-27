# Security Model

## Assets and trust boundaries

ToonForge handles untrusted user input, provider output, uploaded assets, ZIP bundles, natural-language effect requests, credentials, and local workspace files. The current system uses deterministic mocks; no real provider output is trusted merely because a provider name is known.

The principal trust boundaries are:

1. CLI/user input to domain validation.
2. Provider transport to capability output validation and provenance.
3. Filesystem paths and archive members to rooted-path/containment checks.
4. Local key files/environment to encrypted per-user secret storage.
5. Checkpoint/output data to schema validation before restoration or rendering.

## Accounts and sessions

Passwords must contain letters and numbers, have a 12–1024 character policy, and are hashed with Argon2id using per-password salts. Failed logins increment a persistent counter and apply a time-based lock. User IDs are normalized with NFKC/casefold and reject controls, whitespace, and path separators while allowing Unicode letters, marks, and numbers.

Sessions use random bearer tokens. SQLite stores only SHA-256 token hashes. Sessions expire, can be revoked, and are checked on every authenticated operation. Password changes revoke other sessions. Disabled users and expired/revoked sessions are rejected. Project membership and permission ranks are enforced by the account service.

## Storage backend and isolation

The default account backend is SQLite with foreign keys, versioned migrations, transactional writes, and closed connections. Storage backends are injected behind a protocol. User directories use random UUIDs rather than display names. Absolute paths, drive/rooted paths, parent traversal, backslash traversal, symlink escapes, and cross-user references are rejected.

## Secret vault

A workspace master key comes from `TOONFORGE_MASTER_KEY` or a restrictive local key file. HKDF derives a separate AES-GCM key per user using the user ID as salt and a fixed context string. Vault writes use fresh nonces and atomic replacement. Tampering, invalid tags, malformed envelopes, and wrong keys fail closed.

Provider lookup is an internal capability distinct from public metadata. Metadata APIs return only provider name and at most the last four characters. Password hashes, raw tokens, full secrets, and master keys are excluded from logs and account exports. Hosted secret sources must be explicit injectable adapters; values never appear in configuration dumps.

The local master key is not an OS keystore. Workspace copying includes the key boundary; protected backup and access controls remain the operator's responsibility.

## Series Memory, bundles, and assets

Entity IDs and relative artifact paths are validated before persistence. Versions are immutable snapshots. `.toonseries` imports reject absolute/rooted paths, `..`, backslash traversal, symlinks, duplicate names, excessive sizes, checksum mismatches, invalid payload records, and cross-series identity conflicts before writing. Bundles contain data only and are never executed.

Every generated or downloaded asset requires provenance and a license record. Unknown/non-commercial terms block commercial output. Cloned voices require both an affirmative consent flag and a non-empty consent note.

## Provider and model trust

Provider output is treated as untrusted. Structured text must validate against the requested JSON Schema. Resource requirements, credentials, preferences, retries, rate limits, circuit breakers, and timeouts are evaluated before execution. Logs and call records use recursive and textual secret redaction. Model loading is lazy; eviction calls `unload`; memory budgets are enforced.

Plugins execute in-process and therefore require the same trust as installed Python distributions. Plugin entry points are an extension mechanism, not a sandbox.

## Jobs and checkpoints

State, outputs, and item checkpoints are atomically persisted. Cache keys bind stage, inputs, provider, model version, and parameters. A matching checkpoint is restored only when its input identity matches. Cancellation is checked cooperatively during stages and between stages. Time budgets pause work rather than losing checkpoints. Checkpoint data is validated before use, and external side effects are not assumed exactly-once.

## Audio/visual processing

Effect names and parameters are allow-listed and range checked. Adversarial values are rejected or explicitly clamped according to policy. FFmpeg is invoked with argument arrays, never a shell. Output files must exist and pass duration, clipping, loudness, and visual edge checks where applicable.

## Hosted environments

Colab userdata and Kaggle secrets are accessed only through injectable adapters with explicit environment detection. Other clouds use environment-based detection without assuming provider-specific APIs. Hosted execution and physical Windows/macOS/NVIDIA behavior remain unverified until tested on those platforms.

## Reporting and residual risk

Report vulnerabilities privately using `SECURITY.md`. Residual risks include local master-key custody, in-process plugin trust, provider terms, exactly-once external side effects, and unverified hosted/platform execution. These limitations must not be represented as production guarantees.
