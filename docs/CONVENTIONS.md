# Repository Conventions

## Language and formatting

- Python 3.10+ with `from __future__ import annotations` in source modules.
- Four-space indentation, UTF-8, and Black formatting at 100-character line length.
- Ruff rules: E, F, I, B, UP, and SIM, with only the explicit configuration exceptions in `pyproject.toml`.
- Strict mypy for `src`; tests use `PYTHONPATH=src` in local shell commands.
- Public source APIs require type annotations and meaningful docstrings.

## Package boundaries

The import-linter layer order is CLI → plugins → jobs → library → providers → audio_fx → accounts → storage → licensing → env → config → core. Higher layers may depend on lower layers; lower layers must not import higher ones. Dependency injection belongs at composition boundaries such as the CLI and tests.

## Domain and persistence

- Domain objects are Pydantic v2 models with unknown fields forbidden.
- IDs are opaque identifiers; never use user display names or entity names as storage paths.
- JSON and binary artifacts are written atomically. SQLite connections are closed deterministically.
- Versions are immutable snapshots with changelogs. Episode pinning must be explicit.
- Relative artifact paths reject absolute, drive/rooted, parent, backslash traversal, and symlink escapes.

## Security and untrusted data

- Never log passwords, raw bearer tokens, API keys, vault contents, or master keys.
- Use Argon2id for passwords, SHA-256 for token lookup hashes, and AES-GCM with per-user derived keys for vault data.
- Treat provider output, natural-language effects, imports, and archive members as untrusted.
- Cloned voices require both an affirmative consent flag and a non-empty consent note.
- Commercial use blocks unknown and non-commercial license records under the default policy.

## Tests

- Name tests by behavior and include adversarial cases, not only happy paths.
- Use temporary directories and inject clocks, randomness, hardware, secrets, and I/O where useful.
- Deterministic mocks must produce schema-valid structured text and deterministic media.
- Real FFmpeg tests must inspect output, not merely check that a process returned zero.
- Coverage is branch coverage with an 85% per-package requirement; never hide weak tests behind exclusions.

## Documentation and decisions

Keep `README.md`, root policy documents, `docs/CONTEXT.md`, `docs/PROGRESS.md`, `docs/VERIFICATION.md`, and applicable ADRs synchronized with behavior. Record consequential choices in `docs/adr/`. Mark hosted and physical-platform checks unverified until actually run there.
