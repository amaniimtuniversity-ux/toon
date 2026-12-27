from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from toonforge.library.repository import LibraryRepository
from toonforge.storage.workspace import Workspace

ROOT = Path(__file__).resolve().parents[2]
WRAPPER = ROOT / "tests" / "integration" / "cli_slow.py"


def _command(workspace: Path, args: tuple[str, ...], *, slow: bool = False) -> list[str]:
    executable = (
        [sys.executable, str(WRAPPER)] if slow else [sys.executable, "-m", "toonforge.cli.main"]
    )
    return [*executable, "--workspace", str(workspace), "--json", *args]


def _environment(*, slow: bool = False) -> dict[str, str]:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(ROOT / "src")
    environment["TOONFORGE_ROOT"] = str(ROOT)
    if slow:
        environment["TOONFORGE_TEST_SLOW_ANIMATION"] = "1"
    else:
        environment.pop("TOONFORGE_TEST_SLOW_ANIMATION", None)
    return environment


def _cli(
    workspace: Path,
    *args: str,
    input_text: str | None = None,
    timeout: int = 120,
) -> Any:
    result = subprocess.run(
        _command(workspace, args),
        cwd=ROOT,
        env=_environment(),
        input=input_text,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    assert result.returncode == 0, f"{args}: {result.stdout}\n{result.stderr}"
    return json.loads(result.stdout)


def _kill(process: subprocess.Popen[str]) -> None:
    if os.name == "nt":
        process.kill()
    else:
        os.killpg(process.pid, signal.SIGKILL)


def test_real_cli_kill_resume_and_second_episode_reuse(tmp_path: Path) -> None:
    workspace = tmp_path / "scenario"
    password = "abcdefghijkl1"
    user = _cli(
        workspace,
        "user",
        "register",
        "scenario-user",
        "--password-stdin",
        input_text=password,
    )
    user_id = user["id"]
    series = _cli(workspace, "series", "create", "Scenario Show")
    series_id = series["id"]
    first_character = _cli(
        workspace,
        "character",
        "add",
        series_id,
        "Chintu",
        "--alias",
        "चिंटू",
        "--language",
        "hi",
    )
    second_character = _cli(
        workspace,
        "character",
        "add",
        series_id,
        "Dadi",
        "--alias",
        "दादी",
        "--language",
        "hi",
    )
    suggestions = _cli(
        workspace,
        "voice",
        "suggest",
        series_id,
        first_character["id"],
        "--count",
        "1",
    )
    assert len(suggestions) == 1
    preset = _cli(
        workspace,
        "fx",
        "create",
        series_id,
        "Scenario FX",
        "--kind",
        "volume",
        "--param",
        "gain_db=-6",
    )
    voice = _cli(
        workspace,
        "voice",
        "choose",
        series_id,
        suggestions[0]["id"],
        "--effect-preset",
        preset["id"],
    )
    hindi_prompt = "चिंटू और दादी"
    resolved = _cli(workspace, "resolve", hindi_prompt, "--series", series_id)
    assert resolved["status"] == "resolved"
    assert {item["id"] for item in resolved["context"]["characters"]} == {
        first_character["id"],
        second_character["id"],
    }
    first_episode = _cli(
        workspace,
        "episode",
        "new",
        series_id,
        hindi_prompt,
        "--name",
        "Kill and resume",
    )
    episode_id = first_episode["episode"]["id"]

    process = subprocess.Popen(
        _command(workspace, ("episode", "run", series_id, episode_id), slow=True),
        cwd=ROOT,
        env=_environment(slow=True),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=os.name != "nt",
    )
    deadline = time.monotonic() + 30
    markers: list[Path] = []
    while time.monotonic() < deadline:
        markers = list(workspace.rglob("animation-started"))
        if markers:
            break
        if process.poll() is not None:
            stdout, stderr = process.communicate()
            raise AssertionError(f"CLI exited before animation marker: {stdout}\n{stderr}")
        time.sleep(0.02)
    if not markers:
        _kill(process)
        process.communicate(timeout=10)
        raise AssertionError("Timed out waiting for the real CLI animation marker")
    _kill(process)
    process.communicate(timeout=10)
    assert process.returncode != 0
    assert not list(workspace.rglob("final.mp4"))
    checkpoint_states = list(workspace.rglob("checkpoints/state.json"))
    assert checkpoint_states
    for state in checkpoint_states:
        assert isinstance(json.loads(state.read_text(encoding="utf-8")), dict)

    resumed = _cli(workspace, "episode", "resume", series_id, episode_id)
    assert resumed["status"] == "completed"
    assert resumed["stage"] == "final"
    repository = LibraryRepository(Workspace(workspace).ensure())
    first_saved = repository.get_episode(user_id, series_id, episode_id)
    assert first_saved.status == "completed"
    voice_manifest = json.loads(
        (
            repository.workspace.episode_dir(user_id, series_id, episode_id)
            / "audio"
            / "voice_manifest.json"
        ).read_text(encoding="utf-8")
    )
    assert any(clip.get("effect_preset_id") == preset["id"] for clip in voice_manifest["clips"])
    assert len(repository.list_continuity(user_id, series_id)) == 1

    second_episode = _cli(
        workspace,
        "episode",
        "new",
        series_id,
        hindi_prompt,
        "--name",
        "Reuse everything",
    )
    second_id = second_episode["episode"]["id"]
    assert {item["id"] for item in second_episode["episode"]["resolved_context"]["characters"]} == {
        first_character["id"],
        second_character["id"],
    }
    assert voice["id"] in {
        item["id"] for item in second_episode["episode"]["resolved_context"]["voices"]
    }
    assert preset["id"] in {
        item["id"] for item in second_episode["episode"]["resolved_context"]["presets"]
    }
    second_run = _cli(workspace, "episode", "run", series_id, second_id)
    assert second_run["status"] == "completed"
    assert second_run["stage"] == "final"
    assert len(repository.list_continuity(user_id, series_id)) == 2
    assert len(repository.list_voices(user_id, series_id)) == 1
    assert repository.get_episode(user_id, series_id, second_id).status == "completed"
    snapshot = repository.export_snapshot(user_id, series_id)
    assert snapshot["assets"]
    assert all(
        asset["provenance"]["provider"] and asset["license"]["verification"] == "verify"
        for asset in snapshot["assets"]
    )
    asset_count = len(snapshot["assets"])
    _cli(workspace, "episode", "run", series_id, second_id)
    assert len(repository.export_snapshot(user_id, series_id)["assets"]) == asset_count
