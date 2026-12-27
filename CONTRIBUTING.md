# Contributing to ToonForge

Thank you for contributing. ToonForge is an Apache-2.0, provider-agnostic cartoon-studio foundation. This repository currently implements a **mock-only foundation**; do not add real model downloads, credentials, or generated creative assets without an explicit later prompt and licensing review.

## Development setup

Python 3.10 or newer is required.

```bash
python -m venv .venv
. .venv/bin/activate                 # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e '.[dev]'
```

Keep generated workspaces, model weights, secrets, virtual environments, caches, and build products out of version control. Use a disposable workspace for demos and tests.

## Quality gates

Run all gates after every change:

```bash
python -m pytest -q
python -m pytest --cov=toonforge --cov-branch --cov-report=term --cov-fail-under=85 -q
python -m ruff check src tests
python -m black --check src tests
python -m mypy src
lint-imports
```

Do not lower coverage, exclude a module to make a gate pass, suppress warnings, or disable security tests. Format with `python -m black src tests` and fix Ruff findings explicitly.

## Making a change

1. Read `docs/CONTEXT.md`, `docs/ARCHITECTURE.md`, and the applicable ADR.
2. Add a failing test for new behavior, including adversarial cases where relevant.
3. Prefer typed Pydantic contracts, dependency injection, atomic persistence, and lazy optional imports.
4. Keep provider, storage, account, and CLI boundaries intact; run import-linter.
5. Update `docs/PROGRESS.md`, `docs/CONTEXT.md`, and ADRs when behavior or architecture changes.
6. Submit a focused description of the change, test evidence, and any unverified platform limitations.

## Tests and security

Unit tests should be deterministic and use temporary directories. Integration tests may exercise real CLI processes and the bundled FFmpeg binary. Never commit API keys, passwords, session tokens, master keys, or private audio. Validate untrusted provider output and ZIP archives; preserve traversal, symlink, consent, redaction, and checksum checks.

Report vulnerabilities privately as described in `SECURITY.md`.
