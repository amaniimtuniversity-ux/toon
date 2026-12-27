"""Generate the deterministic, generation-free Colab and Kaggle notebooks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "notebooks"
PLATFORMS = {
    "colab": {
        "title": "ToonForge foundation on Colab",
        "description": (
            "Upload or clone the repository, set TOONFORGE_ROOT if needed, and run the cells in order. "
            "This notebook only inspects the environment and initializes local secret adapters; it does not "
            "download models, print secrets, or generate media. Set TOONFORGE_USE_DRIVE=1 after mounting "
            "Google Drive to place the workspace on persistent Drive storage."
        ),
        "workspace": "/content/toonforge",
    },
    "kaggle": {
        "title": "ToonForge foundation on Kaggle",
        "description": (
            "Use a repository checkout and run the cells in order. The default workspace is "
            "`/kaggle/working/toonforge`; Kaggle state is ephemeral unless you choose a persistent mount. "
            "No model download, secret output, or generation call is made."
        ),
        "workspace": "/kaggle/working/toonforge",
    },
}


def _code(*lines: str) -> dict[str, Any]:
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": [f"{line}\n" for line in lines],
    }


def _markdown(text: str) -> dict[str, Any]:
    return {
        "cell_type": "markdown",
        "metadata": {},
        "source": [line + "\n" for line in text.splitlines()],
    }


def build_notebook(platform: str) -> dict[str, Any]:
    config = PLATFORMS[platform]
    default_workspace = config["workspace"]
    return {
        "cells": [
            _markdown(config["title"] + "\n\n" + config["description"]),
            _code(
                "from pathlib import Path",
                "import os",
                "import sys",
                "",
                "root = Path(os.environ.get('TOONFORGE_ROOT', '')).expanduser()",
                "if not root or not (root / 'pyproject.toml').exists():",
                "    root = Path.cwd()",
                "if not (root / 'pyproject.toml').exists():",
                "    raise FileNotFoundError('Set TOONFORGE_ROOT to the ToonForge repository')",
                "sys.path[:0] = [str(root), str(root / 'src')]",
                f"os.environ.setdefault('TOONFORGE_WORKSPACE', '{default_workspace}')",
                "os.environ['TOONFORGE_OFFLINE'] = '1'",
                "print(f'ToonForge root: {root}')",
            ),
            _code(
                "# No pip install or model download: use the imported checkout only.",
                "from scripts.bootstrap_common import bootstrap",
                "from toonforge.env.doctor import run_doctor",
                "result = bootstrap(",
                f"    '{platform}',",
                "    root=root,",
                "    offline=True,",
                ")",
                "print(f'Workspace: {result.workspace}')",
                "print(f'Environment: {result.hardware.environment}; profile: {result.hardware.profile.value}')",
                "print('Secret sources ready (values not printed):', ', '.join(result.secret_source_names))",
                "hardware = result.hardware",
                "for check in run_doctor(hardware):",
                "    print(f'[{check.status}] {check.name}: {check.detail}')",
            ),
            _code(
                "# Deterministic mock-only quickstart; no real provider or model weights.",
                "from scripts.mock_demo import run_mock_demo",
                "demo = run_mock_demo(result.workspace)",
                "assert demo['status'] == 'completed'",
                "print(f\"Mock demo: {demo['status']} at {demo['stage']}; provider={demo['provider']}\")",
                "print(f\"Mock video: {demo['video']}\")",
            ),
            _markdown(
                "The demo uses deterministic mock providers only; it does not perform real story, image, voice, or video generation. For setup and hosted execution commands, see `docs/HOSTED_RUNTIMES.md`."
            ),
        ],
        "metadata": {
            "kernelspec": {
                "display_name": "Python 3",
                "language": "python",
                "name": "python3",
            },
            "language_info": {"name": "python", "version": "3"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }


def generate(output_dir: Path = OUTPUT_DIR) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for platform in PLATFORMS:
        filename = f"{platform}_quickstart.ipynb"
        path = output_dir / filename
        path.write_text(
            json.dumps(build_notebook(platform), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        paths.append(path)
    return paths


def main() -> None:
    for generated in generate():
        print(generated)


if __name__ == "__main__":
    main()
