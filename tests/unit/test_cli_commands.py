from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest
from typer.testing import CliRunner

from toonforge.cli.main import app
from toonforge.providers.mock import write_mock_wav


def _invoke(
    runner: CliRunner,
    workspace: Path,
    *args: str,
    input_text: str | None = None,
) -> object:
    result = runner.invoke(
        app,
        ["--workspace", str(workspace), "--json", *args],
        input=input_text,
    )
    assert result.exit_code == 0, f"{args}: {result.output}\n{result.exception or ''}"
    return result


def _json(runner: CliRunner, workspace: Path, *args: str, input_text: str | None = None):
    result = _invoke(runner, workspace, *args, input_text=input_text)
    return json.loads(result.stdout)


def _series_and_character(runner: CliRunner, workspace: Path, name: str = "CLI Show"):
    series = _json(runner, workspace, "series", "create", name)
    character = _json(
        runner,
        workspace,
        "character",
        "add",
        name,
        "Chintu",
        "--alias",
        "चिंटू",
        "--language",
        "hi",
    )
    return series, character


def test_cli_doctor_providers_config_and_schema(tmp_path: Path) -> None:
    runner = CliRunner()
    workspace = tmp_path / "providers"
    doctor = _json(runner, workspace, "doctor", "--no-internet")
    assert doctor["checks"]
    providers = _json(runner, workspace, "providers", "list")
    assert providers
    explained = _json(runner, workspace, "providers", "explain", "text")
    assert explained["resolution"]
    for capability in (
        "text",
        "tts",
        "voice_design",
        "voice_catalog",
        "image",
        "video",
        "music",
        "sfx",
        "transcribe",
        "align",
        "embed",
    ):
        result = _json(runner, workspace, "providers", "test", capability)
        assert result["capability"] == capability
    assert _json(runner, workspace, "config", "show")["workspace"]
    assert _json(runner, workspace, "config", "validate") == "Configuration is valid"
    schema_path = tmp_path / "schemas.json"
    _invoke(runner, workspace, "schema", "export", "--output", str(schema_path))
    assert "models" in json.loads(schema_path.read_text(encoding="utf-8"))


def test_cli_account_password_keys_and_delete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = CliRunner()
    workspace = tmp_path / "accounts"
    old_password = "abcdefghijkl1"
    new_password = "abcdefghijkl2"
    secret = "super-secret-1234"
    _json(
        runner,
        workspace,
        "user",
        "register",
        "alice",
        "--password-stdin",
        input_text=old_password,
    )
    assert _json(runner, workspace, "user", "whoami")["userid"] == "alice"
    _json(
        runner,
        workspace,
        "keys",
        "set",
        "mock",
        "--secret-stdin",
        input_text=secret,
    )
    listed_result = _invoke(runner, workspace, "keys", "list")
    listed = json.loads(listed_result.stdout)
    assert listed == [{"provider": "MOCK", "last4": "1234"}]
    assert secret not in listed_result.stdout
    assert _json(runner, workspace, "keys", "remove", "mock")["removed"] is True
    _invoke(runner, workspace, "user", "logout")
    _json(
        runner,
        workspace,
        "user",
        "login",
        "alice",
        "--password-stdin",
        input_text=old_password,
    )
    passwords = iter((old_password, new_password))
    monkeypatch.setattr("toonforge.cli.main.getpass.getpass", lambda _prompt: next(passwords))
    _invoke(runner, workspace, "user", "passwd")
    _invoke(runner, workspace, "user", "logout")
    _json(
        runner,
        workspace,
        "user",
        "login",
        "alice",
        "--password-stdin",
        input_text=new_password,
    )
    export_path = tmp_path / "account-export.zip"
    _invoke(runner, workspace, "user", "delete", "--export", str(export_path))
    assert export_path.is_file()
    with zipfile.ZipFile(export_path) as archive:
        assert "account.json" in archive.namelist()
        assert not any(name.endswith("secrets.enc") for name in archive.namelist())
        assert secret.encode() not in b"".join(archive.read(name) for name in archive.namelist())
    assert not (workspace / ".session").exists()


def test_cli_series_character_history_and_bundle(tmp_path: Path) -> None:
    runner = CliRunner()
    first = tmp_path / "first"
    series, character = _series_and_character(runner, first)
    series_id = series["id"]
    character_id = character["id"]
    assert _json(runner, first, "series", "list")[0]["id"] == series_id
    assert _json(runner, first, "series", "show", series_id)["name"] == "CLI Show"
    bundle = tmp_path / "cli-show.toonseries"
    _invoke(runner, first, "series", "export", series_id, "--output", str(bundle))
    assert bundle.is_file()
    _json(runner, first, "series", "edit", series_id, "--logline", "updated")
    assert len(_json(runner, first, "series", "history", series_id)) == 2
    assert _json(runner, first, "series", "diff", series_id, "1", "2")
    assert _json(runner, first, "series", "rollback", series_id, "1")["bible"]["logline"] == ""

    edited = _json(
        runner,
        first,
        "character",
        "edit",
        series_id,
        character_id,
        "--name",
        "Chintu Edited",
        "--visual-description",
        "new description",
    )
    assert edited["current_version"] == 2
    assert _json(runner, first, "character", "list", series_id)[0]["id"] == character_id
    assert (
        _json(runner, first, "character", "show", series_id, character_id)["name"]
        == "Chintu Edited"
    )
    assert len(_json(runner, first, "character", "history", series_id, character_id)) == 2
    restored = _json(runner, first, "character", "rollback", series_id, character_id, "1")
    assert restored["name"] == "Chintu"
    _invoke(runner, first, "character", "remove", series_id, character_id)
    assert _json(runner, first, "character", "list", series_id) == []

    second = tmp_path / "second"
    _json(
        runner,
        second,
        "user",
        "register",
        "bob",
        "--password-stdin",
        input_text="abcdefghijkl1",
    )
    imported = _json(runner, second, "series", "import", str(bundle))
    assert imported["name"] == "CLI Show"
    assert _json(runner, second, "series", "show", imported["id"])["id"] == imported["id"]


def test_cli_voice_and_effect_workflows(tmp_path: Path) -> None:
    runner = CliRunner()
    workspace = tmp_path / "voices"
    series, character = _series_and_character(runner, workspace)
    series_id = series["id"]
    character_id = character["id"]
    preset = _json(
        runner,
        workspace,
        "fx",
        "create",
        series_id,
        "Voice FX",
        "--kind",
        "volume",
        "--param",
        "gain_db=-6",
    )
    suggestions = _json(
        runner, workspace, "voice", "suggest", series_id, character_id, "--count", "2"
    )
    assert len(suggestions) == 2
    assert _json(runner, workspace, "voice", "audition", series_id)
    designed = _json(
        runner,
        workspace,
        "voice",
        "design",
        series_id,
        character_id,
        "--prompt",
        "warm Hindi narrator",
    )
    assert designed
    chosen = _json(
        runner,
        workspace,
        "voice",
        "choose",
        series_id,
        suggestions[0]["id"],
        "--effect-preset",
        preset["id"],
    )
    assert chosen["default_effect_chain_id"] == preset["id"]
    voices = _json(runner, workspace, "voice", "list", series_id)
    assert voices[0]["id"] == chosen["id"]
    preview = tmp_path / "preview.wav"
    _invoke(
        runner,
        workspace,
        "voice",
        "preview",
        series_id,
        chosen["id"],
        str(preview),
        "--text",
        "Hello",
    )
    assert preview.is_file() and preview.stat().st_size > 44

    assert _json(runner, workspace, "fx", "list")
    edited = _json(
        runner,
        workspace,
        "fx",
        "edit",
        series_id,
        preset["id"],
        "volume",
        "--param",
        "gain_db=-3",
    )
    assert edited["current_version"] == 2
    source = write_mock_wav(tmp_path / "input.wav", seconds=0.2)
    builtin_output = tmp_path / "builtin.wav"
    _invoke(
        runner,
        workspace,
        "fx",
        "apply",
        str(source),
        "--preset",
        "Robot",
        "--output",
        str(builtin_output),
    )
    assert builtin_output.is_file()
    custom_output = tmp_path / "custom.wav"
    _invoke(
        runner,
        workspace,
        "fx",
        "apply",
        str(source),
        "--preset",
        preset["id"],
        "--series",
        series_id,
        str(custom_output),
    )
    assert custom_output.is_file()
    natural = _json(runner, workspace, "fx", "from-text", "make a radio effect")
    assert natural["chain"]["nodes"]
    assert natural["filtergraph"]


def test_cli_episode_run_resume_and_cache(tmp_path: Path) -> None:
    runner = CliRunner()
    workspace = tmp_path / "episodes"
    series, _character = _series_and_character(runner, workspace)
    series_id = series["id"]
    first = _json(
        runner,
        workspace,
        "episode",
        "new",
        series_id,
        "चिंटू goes to the park",
        "--name",
        "First",
    )
    first_id = first["episode"]["id"]
    paused = _json(
        runner, workspace, "episode", "run", series_id, first_id, "--until", "storyboard"
    )
    assert paused["status"] == "paused"
    assert (
        _json(runner, workspace, "episode", "resume", series_id, first_id)["status"] == "completed"
    )

    second = _json(
        runner,
        workspace,
        "episode",
        "new",
        series_id,
        "Chintu goes to the park",
        "--name",
        "Second",
    )
    second_id = second["episode"]["id"]
    paused = _json(runner, workspace, "run", series_id, second_id, "--until", "script")
    assert paused["status"] == "paused"
    assert _json(runner, workspace, "resume", series_id, second_id)["status"] == "completed"
    stats = _json(runner, workspace, "cache", "stats")
    assert stats["objects"] >= 0
    assert _json(runner, workspace, "cache", "clear")["removed"] >= 0
    assert _json(runner, workspace, "cache", "stats")["objects"] == 0
