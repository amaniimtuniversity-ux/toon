# Architecture

## 1. Goals and boundaries

ToonForge separates creative domain state, provider execution, durable jobs, local persistence, and presentation. The Prompt 1 implementation is a mock-only foundation: deterministic providers prove contracts without downloading weights or performing real generation.

The package uses a `src` layout and supports Python 3.10+. Optional GPU, UI, Colab, and server dependencies are installed through extras. Core startup does not require Torch.

## 2. Component overview

- **Core:** validated Pydantic domain models, errors, IDs, paths, events, and FFmpeg process boundary.
- **Config/env:** layered configuration, profiles, secret parsing/redaction, hardware detection, and offline doctor.
- **Storage:** relocatable workspaces, atomic persistence, content-addressed cache, asset provenance, and safe ZIP primitives.
- **Accounts:** SQLite persistence, Argon2id, sessions, roles, encrypted CLI sessions, and per-user secret vaults.
- **Library:** versioned Series Memory, multilingual resolution, voices, effects, continuity, bundles, SFX, and music assets.
- **Providers:** capability interfaces, metadata registry, resolver, deterministic mocks, reliability, and model lifecycle.
- **Jobs:** validated DAG stages, persistent checkpoints, cache identity, retries, progress, cancellation, budgets, and resume.
- **Audio FX:** validated effect chains, built-in/user presets, deterministic FFmpeg compilers, and output inspection.
- **CLI/plugins:** lazy composition root, user workflows, schema export, and entry-point extension boundary.

## 3. End-to-end flow

```mermaid
flowchart LR
    U[User / CLI] --> A[Accounts and secret vault]
    U --> C[Layered config and env detection]
    U --> L[Series Memory]
    L --> R[Multilingual resolver]
    R --> X[Frozen ResolvedContext and pinned versions]
    X --> P[Provider resolver]
    C --> P
    A --> P
    P --> M[Deterministic capability mocks]
    X --> J[Persistent DAG job engine]
    M --> J
    J --> K[Atomic stage and item checkpoints]
    K --> S[Series assets and provenance]
    J --> F[FFmpeg audio and visual effects]
    F --> O[Final mock episode artifacts]
    K -. kill / restart .-> J
```

## 4. Data and control flow

The CLI composes workspace, repository, account, registry, resolver, and engine instances. Requests are validated at domain boundaries. A series is edited through versioned repository methods; an episode resolution freezes entity versions. The job engine loads persistent state, restores matching checkpoints, executes unfinished DAG stages, and atomically saves outputs after work. Assets receive provenance and licensing records before entering Series Memory or bundles.

Provider resolution considers explicit preferences, hardware, internet, GPU/VRAM/RAM/disk, and current-user credentials. Reliability wrappers handle transient failures without exposing secrets. Cache identity includes stage, inputs, provider, model version, and effective parameters.

## 5. Persistence and transactions

Workspaces use UUID user directories and opaque entity IDs. Series JSON, checkpoints, cache indexes, and vault envelopes use atomic writes. SQLite migrations are versioned and connections are closed deterministically. Job state and outputs live below the episode directory so a workspace can be moved and resumed.

Exactly-once external side effects are not promised. Adapters must make their own idempotency arrangements when introduced.

## 6. Security architecture

Path containment, rooted-path rejection, symlink refusal, archive validation, checksum verification, Argon2id, hashed/revocable sessions, AES-GCM vaults, masked secret metadata, effect validation, and cloned-voice consent are cross-cutting invariants. See `SECURITY_MODEL.md` for the threat model.

## 7. Operations and observability

`doctor` reports actionable PASS/WARN/FAIL checks and supports JSON and offline operation. Structured logs recursively redact secrets. Stage/item events expose progress and ETA. Hardware profiles support LITE, STANDARD, GPU_12GB, GPU_16GB, and MULTI_GPU. Colab and Kaggle bootstrap scripts create an ephemeral workspace and run offline checks.

## 8. Extensibility

New providers implement capability interfaces and register through code or a `toonforge.providers` entry point. Account storage and hosted secret sources are injectable adapters. New stages declare typed inputs and outputs and use checkpoints for item-level resume. New effects use validated parameter limits and deterministic compilers. New UI/server applications should consume the same services rather than duplicate persistence logic.

## 9. Verification strategy

Unit tests cover contracts and adversarial inputs; integration tests exercise real CLI processes, FFmpeg, kill/resume, and complete mock workflows. Branch coverage is enforced per named package at 85% or higher. Black, Ruff, strict mypy, and import-linter run alongside tests. Hosted and physical platforms require explicit manual verification.

## 10. Roadmap B–G

These are **future directions**, not claims of completed Prompt 1 functionality.

| Track | Direction | Required foundation |
| --- | --- | --- |
| **B — Real providers** | Opt-in REST/local adapters, validated outputs, licensing, provenance | Capability contracts, secrets, resolver, reliability, contract suite |
| **C — Generation pipelines** | Real story, image, voice, music, SFX, animation, and edit stages | Durable checkpoints, cache identity, model lifecycle, resumability |
| **D — Product interfaces** | Optional Streamlit/Gradio/FastAPI experiences using the same services | Typed domain APIs, auth/session integration, explicit job controls |
| **E — Scale and deployment** | Hosted workspaces, remote object storage, queues, autoscaling, metrics/tracing | Adapter boundaries, idempotency, operational security, platform tests |
| **F — Platform excellence** | Windows/macOS/Linux, physical NVIDIA, Colab/Kaggle verification | CI matrix, path tests, measured performance, manual checklists |
| **G — Production governance** | Release process, audits, license review, backup/recovery, support policies | CHANGELOG, SECURITY, ADRs, verified provenance and reproducible releases |

Prompt 1 stops before real generation or production deployment. Each later track requires its own explicit prompt and verification evidence.
