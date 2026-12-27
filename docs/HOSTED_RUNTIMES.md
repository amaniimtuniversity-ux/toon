# Hosted runtime checklist

ToonForge's hosted notebooks and bootstrap scripts are **environment inspection and setup tools only**. They do not download model weights or generate a story, image, voice, or video. Provider use remains mock-only in this repository. Run the manual checks below on the actual hosted runtime; local tests do not prove Colab, Kaggle, Drive, GPU, or hosted-secret availability.

## Preparation

- [ ] Use Python 3.10, 3.11, or 3.12 and a repository checkout containing `pyproject.toml`.
- [ ] Set `TOONFORGE_ROOT` if the checkout is not the current directory.
- [ ] Set `TOONFORGE_WORKSPACE` to a writable directory. Colab defaults to `/content/toonforge`; Kaggle defaults to `/kaggle/working/toonforge`.
- [ ] For persistent Colab state, mount Google Drive, set `TOONFORGE_USE_DRIVE=1`, and optionally set `TOONFORGE_DRIVE_MOUNT`. Confirm the selected directory survives a runtime restart.
- [ ] Put provider credentials in the platform secret store or environment. Do not paste credentials into notebooks, source, logs, or bundles.

## Colab

1. Open `notebooks/colab_quickstart.ipynb` and run all cells in order. The notebook uses an offline, imported checkout and performs no installation or generation.
2. Alternatively, run `TOONFORGE_OFFLINE=1 bash scripts/bootstrap_colab.sh` after dependencies are available.
3. To install the local checkout and its FFmpeg runtime extra explicitly, omit `TOONFORGE_OFFLINE=1`: `bash scripts/bootstrap_colab.sh`.
4. Confirm the output names the Colab environment, selected workspace, and initialized secret sources without printing values.
5. Check `doctor --no-internet` output. Record GPU/VRAM, RAM, disk, FFmpeg, and profile; warnings are environment facts, not permission to claim a hosted GPU test.
6. Restart the runtime and verify that the chosen persistent workspace and non-secret configuration remain available.

## Kaggle

1. Open `notebooks/kaggle_quickstart.ipynb` and run all cells in order. The notebook uses an offline, imported checkout and performs no installation or generation.
2. Alternatively, run `TOONFORGE_OFFLINE=1 bash scripts/bootstrap_kaggle.sh` after dependencies are available.
3. To install the local checkout and its FFmpeg runtime extra explicitly, omit `TOONFORGE_OFFLINE=1`: `bash scripts/bootstrap_kaggle.sh`.
4. Confirm the output names the Kaggle environment, selected workspace, and initialized secret sources without printing values.
5. Check `doctor --no-internet` output and record the actual runtime resources. Do not infer hosted verification from this checklist.
6. Use a persistent input/output mount if state must survive a kernel restart, then verify it after restart.

## Required manual evidence

For each hosted runtime actually tested, record the runtime name and date, Python version, selected profile, GPU name/VRAM or “no GPU detected,” FFmpeg/ffprobe availability, doctor result, workspace persistence result, and secret-adapter result. A successful local mock pipeline is not evidence of hosted media generation. If a check cannot be run, leave it explicitly **NOT VERIFIED**.

## Local verification

```bash
python scripts/make_notebooks.py
PYTHONPATH=src pytest -q tests/unit/test_bootstrap.py
TOONFORGE_OFFLINE=1 TOONFORGE_WORKSPACE=/tmp/toonforge-colab bash scripts/bootstrap_colab.sh
TOONFORGE_OFFLINE=1 TOONFORGE_WORKSPACE=/tmp/toonforge-kaggle bash scripts/bootstrap_kaggle.sh
```

The generator writes both notebooks deterministically. After changing the generator or bootstrap behavior, commit the regenerated notebooks and rerun the complete quality gate.
