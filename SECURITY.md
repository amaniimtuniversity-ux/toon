# Security Policy

## Supported versions

Security fixes are applied to the current development branch. The Prompt 1 foundation has no published release branches; users should test the latest source before relying on it in production.

## Reporting a vulnerability

Do not open a public issue for a suspected vulnerability. Report it privately to the project maintainers via the repository's private security advisory function where available, or through the maintainer contact listed in the project profile. Include:

- the affected version or commit;
- reproduction steps and a minimal proof of concept;
- impact and affected platform;
- any workaround you have identified.

Please allow reasonable time for triage and a fix before public disclosure. Do not include real credentials, private voices, or personal data in a report; use synthetic fixtures.

## Security model

The application's current threat model and mitigations are documented in `docs/SECURITY_MODEL.md`. Important boundaries include UUID-scoped paths, rooted-path rejection, atomic writes, Argon2id password hashing, hashed and expiring sessions, per-user AES-GCM encryption, secret redaction, consent-checked voice cloning, safe ZIP extraction, asset checksums, and validation of provider/effect output.

The local master key is a file or environment secret, not an OS keystore. Copying a workspace also copies that security boundary. Keep workspaces and backups access-controlled.

## Known limitations

ToonForge currently uses deterministic mocks rather than real generation providers. Hosted Colab/Kaggle adapters are dependency-injected and require platform-specific verification. No claim of exactly-once external side effects or production hosted multi-tenancy is made.

## Supported security practices

- Rotate `TOONFORGE_MASTER_KEY` and provider credentials through an approved secret manager.
- Never print full provider secrets, password hashes, raw session tokens, or vault contents.
- Treat exported bundles and provider output as untrusted data.
- Run FFmpeg with argument arrays and validate effect parameters before compilation.
- Keep dependencies updated and review third-party model licenses before enabling real providers.
