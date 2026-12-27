# Verification record

Date: 2026-12-27  
Environment: Linux, Python 3.13.18, 2 CPUs, approximately 1.9 GB RAM. FFmpeg was discovered through `imageio-ffmpeg` at `/usr/local/lib/python3.13/site-packages/imageio_ffmpeg/binaries/ffmpeg-linux-x86_64-v9.0.2`. `ffprobe` is not installed; duration tests use the documented FFmpeg fallback.

All commands below were run from `/home/user/toonforge` against the final source state unless stated otherwise. Raw logs are retained as `/tmp/toonforge-final-*.log`; the combined quality-gate log is `/tmp/toonforge-final-verify-script.log`.

## 1. Final quality gate

```bash
bash scripts/verify.sh
```

Observed result: exit **0**. The script runs Black, Ruff, strict mypy, import-linter, the normal suite, branch coverage, the per-package gate, and doctor.

```text
Black: 125 files would be left unchanged.
Ruff: All checks passed!
mypy: Success: no issues found in 77 source files
import-linter: Analyzed 69 files, 194 dependencies.
               layered architecture KEPT
               Contracts: 1 kept, 0 broken.
pytest: 181 passed in 43.44s
coverage pytest: 181 passed in 48.61s
TOTAL: 5109 statements, 287 missed lines, 1286 branches, 181 partial branches
Required test coverage of 85% reached. Total coverage: 92.37%
per-package gate: PASS for every required package
doctor --no-internet: exit 0
```

Coverage is measured with branch analysis and **no CLI or plugin source omissions**. The final package measurements are:

| Package | Covered statements+branches |
| --- | ---: |
| accounts | 90.49% |
| audio_fx | 96.67% |
| config | 93.17% |
| core | 98.75% |
| cli | 85.16% |
| env | 100% |
| jobs | 90.74% |
| library | 89.97% |
| licensing | 89.38% |
| observability | 100% |
| providers | 96.05% |
| storage | 95.28% |

`python scripts/check_coverage.py /tmp/toonforge-coverage.json` independently rejected low/missing-package test fixtures and accepted this report.

## 2. Warnings-as-errors suite

```bash
PYTHONPATH=src python -W error -m pytest -q
```

```text
181 passed in 45.27s
```

Exit code: **0**.

## 3. Doctor and no-torch check

```bash
PYTHONPATH=src python -m toonforge.cli.main doctor --no-internet
PYTHONPATH=src python -m toonforge.cli.main --json doctor --no-internet
```

Observed text output:

```text
Environment: local | profile: LITE
[PASS] Python environment: Linux; 2 CPUs; 1.9 GB RAM
[WARN] Memory: Only 1.9 GB RAM | Fix: Use LITE profile and local draft providers
[WARN] GPU: No GPU detected; CPU/mock providers remain usable | Fix: Install a compatible NVIDIA driver for local GPU providers
[PASS] Disk: 19.9 GB free
[PASS] FFmpeg: /usr/local/lib/python3.13/site-packages/imageio_ffmpeg/binaries/ffmpeg-linux-x86_64-v9.0.2
[WARN] Internet: not reachable; local/mock providers still work | Fix: Check network or use local providers
[PASS] Runtime: local; profile=LITE
```

Both commands exited **0**. JSON contained seven checks with statuses `PASS`, `WARN`, `WARN`, `PASS`, `PASS`, `WARN`, `PASS`.

A second run used a temporary `sitecustomize.py` import blocker for `torch`:

```bash
PYTHONPATH=/tmp/toonforge-no-torch:src python -m toonforge.cli.main doctor --no-internet
```

It exited **0** and printed the same seven environment checks. This verifies the no-torch path, not a physical GPU.

## 4. CLI startup

Five fresh `python -m toonforge.cli.main --help` processes were measured with `time.perf_counter()`:

```text
help_runs_seconds=0.244186,0.218553,0.225878,0.202892,0.214720
help_median_seconds=0.218553
help_max_seconds=0.244186
```

All five were below one second. This is a Linux measurement, not a universal platform guarantee.

## 5. Bootstrap, notebooks, and shell checks

```bash
PYTHONPATH=src pytest -q tests/unit/test_bootstrap.py
bash -n scripts/bootstrap_colab.sh scripts/bootstrap_kaggle.sh scripts/verify.sh scripts/demo.sh
```

Observed results:

```text
7 passed in 3.00s
shell syntax: exit 0
```

The tests cover offline bootstrap, explicit installation with a fake runner, hosted secret adapters, workspace/mount selection, notebook validity/execution, and generator synchronization. Hosted Colab/Kaggle execution was **not** performed.

## 6. End-to-end demo

```bash
bash scripts/demo.sh
```

Observed output:

```text
Demo workspace: /tmp/toonforge-demo.2f9xSO
Episode status: completed (stage=final)
Final video: render/final.mp4
Provenance: provenance/final.json
```

The demo registered a local user, created a series, character, location, and prop, resolved the prompt, created an episode, and completed the deterministic seven-stage mock pipeline. The integration suite additionally proves a real CLI subprocess can be killed at animation, resumed from checkpoints, and followed by a second episode reusing the same characters, voice, and effect preset without duplicate assets.

## 7. Inventory and marker checks

```text
required_files=23; missing_or_empty=[]
adr_count=18
model_weight_files=[]
notebook_sizes=colab_quickstart.ipynb:3297 bytes; kaggle_quickstart.ipynb:3198 bytes
```

The source marker scan found no TODO/FIXME/XXX markers and no explicit `raise NotImplementedError`. Four `pass` statements were inspected and are intentional exception/fallback control flow, not placeholder implementations.

Top-level source tree:

```text
.
├── config/                 # defaults and five hardware profiles
├── docs/                   # handoff, audit, verification, ADRs
├── notebooks/              # Colab and Kaggle quickstarts
├── scripts/                # bootstrap, demo, verification, notebook generation
├── src/toonforge/          # accounts, audio_fx, cli, config, core, env,
│                           # jobs, library, licensing, observability, providers,
│                           # storage
└── tests/                  # unit, contract, integration, fixtures
```

## 8. Strict audit result

`docs/AUDIT_PROMPT1.md` contains **94 DONE, 0 PARTIAL, 0 MISSING** rows. The overall implementation audit is complete for the tested local/mock foundation scope. This does **not** claim real generation, model weights, physical Windows/macOS/NVIDIA hardware, hosted Colab/Kaggle/Drive execution, hosted secret retrieval, or hosted GitHub Actions execution.

## 9. Wheel and separate-install configuration check

```bash
python -m pip wheel --no-deps --no-build-isolation -w /tmp/toonforge-final-wheel .
python -m pip install --no-deps --target /tmp/toonforge-final-install /tmp/toonforge-final-wheel/*.whl
```

Observed result: `toonforge-0.1.0-py3-none-any.whl` built and installed successfully. Inspection found `toonforge/config/default.yaml` and `toonforge/config/profiles/lite.yaml`; from `/tmp` with only the separate install on `PYTHONPATH`, `ConfigLoader().load(profile="lite")` returned `LITE`.

## 10. Platform qualification still required

- Run `.github/workflows/ci.yml` on GitHub Actions for the configured Ubuntu/Windows × Python 3.10/3.11/3.12 matrix.
- Run Windows 10/11 and macOS locally or in CI; exercise long paths, Unicode/Hindi names, symlinks, and FFmpeg there.
- Run physical NVIDIA GPU detection/profile tests and real local provider tests when a provider is explicitly added.
- Execute `docs/HOSTED_RUNTIMES.md` on Colab and Kaggle, including Drive persistence and approved hosted secret sources.
- Perform explicit opt-in real-provider generation tests only after credentials, model/asset licenses, safety review, and provenance requirements are approved.
