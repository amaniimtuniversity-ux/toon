"""Shared implementation for the Colab and Kaggle Python bootstrap entry points."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from toonforge.accounts.secret_sources import SecretSourceChain, build_secret_source_chain
from toonforge.env.hardware import EnvironmentDetector, HardwareInfo


@dataclass
class BootstrapResult:
    root: Path
    workspace: Path
    hardware: HardwareInfo
    secret_sources: SecretSourceChain
    doctor_returncode: int

    @property
    def secret_source_names(self) -> list[str]:
        return [source.__class__.__name__ for source in self.secret_sources.sources]


def _run_command(command: list[str], environ: Mapping[str, str]) -> None:
    subprocess.run(command, env=dict(environ), check=True)


def bootstrap(
    environment: str,
    *,
    root: Path | None = None,
    workspace: Path | None = None,
    offline: bool | None = None,
    environ: Mapping[str, str] | None = None,
    install_runner: Callable[[list[str], Mapping[str, str]], None] | None = None,
    doctor_runner: Callable[[Mapping[str, str]], int] | None = None,
) -> BootstrapResult:
    """Install if requested, select a workspace, initialize secrets, and run doctor."""
    if environment not in {"colab", "kaggle"}:
        raise ValueError(f"Unsupported bootstrap environment: {environment}")
    env = dict(os.environ if environ is None else environ)
    project_root = root or Path(env.get("TOONFORGE_ROOT", Path(__file__).resolve().parents[1]))
    project_root = project_root.expanduser().resolve()
    if not (project_root / "pyproject.toml").is_file():
        raise FileNotFoundError(f"Not a ToonForge checkout: {project_root}")
    is_offline = offline if offline is not None else env.get("TOONFORGE_OFFLINE") == "1"
    default_workspace = (
        "/content/toonforge" if environment == "colab" else "/kaggle/working/toonforge"
    )
    selected_workspace = workspace or Path(env.get("TOONFORGE_WORKSPACE", default_workspace))
    if environment == "colab" and env.get("TOONFORGE_USE_DRIVE") == "1":
        mount = Path(env.get("TOONFORGE_DRIVE_MOUNT", "/content/drive/MyDrive"))
        if mount.exists():
            selected_workspace = mount / "toonforge"
    selected_workspace = selected_workspace.expanduser().resolve()
    try:
        selected_workspace.mkdir(parents=True, exist_ok=True)
    except OSError:
        # Hosted defaults are rooted at /content or /kaggle. Local validation and
        # restricted sandboxes may not be able to create those absolute roots.
        selected_workspace = (Path.cwd() / ".toonforge" / environment).resolve()
        selected_workspace.mkdir(parents=True, exist_ok=True)
        print(
            f"Warning: default workspace was not writable; using {selected_workspace}",
            file=sys.stderr,
        )

    process_env = os.environ.copy()
    process_env.update(env)
    python_path = str(project_root / "src")
    if project_root.exists():
        python_path += os.pathsep + str(project_root)
    if process_env.get("PYTHONPATH"):
        python_path += os.pathsep + process_env["PYTHONPATH"]
    process_env["PYTHONPATH"] = python_path
    process_env["TOONFORGE_WORKSPACE"] = str(selected_workspace)
    process_env["TOONFORGE_ROOT"] = str(project_root)
    process_env.setdefault("TOONFORGE_ENVIRONMENT", environment)
    sys.path.insert(0, str(project_root / "src"))
    sys.path.insert(0, str(project_root))

    if not is_offline:
        extra = "colab"  # Kaggle uses the same FFmpeg-capable runtime extra.
        command = [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "-e",
            f"{project_root}[{extra}]",
        ]
        (install_runner or _run_command)(command, process_env)

    hardware = EnvironmentDetector(environ=process_env).detect(check_internet=False)
    secret_sources = build_secret_source_chain(
        environment=hardware.environment,
        environ=process_env,
        dotenv_path=project_root / ".env",
    )
    if doctor_runner is not None:
        doctor_returncode = doctor_runner(process_env)
    else:
        completed = subprocess.run(
            [sys.executable, "-m", "toonforge.cli.main", "doctor", "--no-internet"],
            env=process_env,
            check=False,
        )
        doctor_returncode = completed.returncode
    if doctor_returncode != 0:
        raise RuntimeError(f"ToonForge doctor failed with exit code {doctor_returncode}")
    return BootstrapResult(
        root=project_root,
        workspace=selected_workspace,
        hardware=hardware,
        secret_sources=secret_sources,
        doctor_returncode=doctor_returncode,
    )


def main(environment: str) -> None:
    result = bootstrap(environment)
    print(f"ToonForge root: {result.root}")
    print(f"Workspace: {result.workspace}")
    print(f"Environment: {result.hardware.environment}; profile: {result.hardware.profile.value}")
    print(f"Secret sources ready (values not printed): {', '.join(result.secret_source_names)}")


if __name__ == "__main__":
    main("colab")
