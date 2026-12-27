from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.bootstrap_common import bootstrap  # noqa: E402
from scripts.make_notebooks import build_notebook  # noqa: E402


def _notebook_code(path: Path) -> str:
    notebook = json.loads(path.read_text(encoding="utf-8"))
    assert notebook["nbformat"] == 4
    code_cells = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
    assert code_cells
    return "\n\n".join("".join(cell["source"]) for cell in code_cells)


def test_notebook_files_match_generator() -> None:
    for platform in ("colab", "kaggle"):
        path = ROOT / "notebooks" / f"{platform}_quickstart.ipynb"
        expected = json.dumps(build_notebook(platform), ensure_ascii=False, indent=2) + "\n"
        assert path.read_text(encoding="utf-8") == expected


def test_notebooks_are_valid_and_execute_without_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("colab_quickstart.ipynb", "kaggle_quickstart.ipynb"):
        code = _notebook_code(ROOT / "notebooks" / name)
        compile(code, name, "exec")
        monkeypatch.setenv("TOONFORGE_ROOT", str(ROOT))
        monkeypatch.setenv("TOONFORGE_WORKSPACE", str(tmp_path / name))
        monkeypatch.setenv("PYTHONPATH", str(ROOT / "src"))
        namespace: dict[str, object] = {"__name__": "__notebook__"}
        exec(compile(code, name, "exec"), namespace)  # noqa: S102 - test notebook execution
        hardware = namespace["hardware"]
        assert hardware is not None
        assert hardware.environment in {"local", "colab", "kaggle"}
        demo = namespace["demo"]
        assert demo["status"] == "completed"
        assert demo["provider"] == "mock"


def test_bootstrap_offline_uses_requested_workspace_and_hosted_secrets(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    result = bootstrap(
        "colab",
        root=ROOT,
        workspace=workspace,
        offline=True,
        environ={"TOONFORGE_ROOT": str(ROOT)},
        doctor_runner=lambda _environ: 0,
    )
    assert result.workspace == workspace.resolve()
    assert result.hardware.environment == "colab"
    assert "ColabUserdataSecretSource" in result.secret_source_names
    assert result.doctor_returncode == 0


def test_bootstrap_explicit_install_and_kaggle_secret_adapter(tmp_path: Path) -> None:
    commands: list[list[str]] = []
    environments: list[dict[str, str]] = []

    def install(command: list[str], environ: dict[str, str]) -> None:
        commands.append(command)
        environments.append(dict(environ))

    result = bootstrap(
        "kaggle",
        root=ROOT,
        workspace=tmp_path / "kaggle",
        offline=False,
        environ={"TOONFORGE_ROOT": str(ROOT)},
        install_runner=install,
        doctor_runner=lambda _environ: 0,
    )
    assert len(commands) == 1
    assert "-e" in commands[0]
    assert any(str(ROOT) in part for part in commands[0])
    assert environments[0]["TOONFORGE_WORKSPACE"] == str((tmp_path / "kaggle").resolve())
    assert result.hardware.environment == "kaggle"
    assert "KaggleSecretSource" in result.secret_source_names


def test_colab_drive_workspace_is_explicit_and_writable(tmp_path: Path) -> None:
    mount = tmp_path / "drive"
    mount.mkdir()
    result = bootstrap(
        "colab",
        root=ROOT,
        offline=True,
        environ={
            "TOONFORGE_ROOT": str(ROOT),
            "TOONFORGE_USE_DRIVE": "1",
            "TOONFORGE_DRIVE_MOUNT": str(mount),
        },
        doctor_runner=lambda _environ: 0,
    )
    assert result.workspace == mount / "toonforge"
    assert result.workspace.is_dir()


def test_bootstrap_rejects_invalid_platform(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unsupported"):
        bootstrap("other", root=ROOT, workspace=tmp_path, offline=True)


@pytest.mark.skipif(shutil.which("bash") is None, reason="shell bootstrap requires bash")
def test_offline_bootstrap_scripts_run(tmp_path: Path) -> None:
    for script in ("bootstrap_colab.sh", "bootstrap_kaggle.sh"):
        environment = os.environ.copy()
        environment.update(
            {
                "TOONFORGE_OFFLINE": "1",
                "TOONFORGE_ROOT": str(ROOT),
                "TOONFORGE_WORKSPACE": str(tmp_path / script),
                "PYTHONPATH": str(ROOT / "src"),
            }
        )
        result = subprocess.run(
            ["bash", str(ROOT / "scripts" / script)],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        assert result.returncode == 0, result.stderr + result.stdout
        assert "Environment:" in result.stdout
        assert "Secret sources ready" in result.stdout
        assert "FFmpeg" in result.stdout
