from __future__ import annotations

import builtins
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

import toonforge.accounts.secret_sources as secret_sources
import toonforge.audio_fx.apply as audio_apply
import toonforge.core.ffmpeg as ffmpeg
import toonforge.env.doctor as doctor
from toonforge.accounts.secret_sources import (
    ColabUserdataSecretSource,
    KaggleSecretSource,
    SecretSourceChain,
)
from toonforge.audio_fx.natural_language import chain_from_natural_language
from toonforge.core.errors import FFmpegNotFoundError, ValidationError
from toonforge.core.models import (
    EffectChain,
    VisualEffectChain,
    VoiceDesign,
)
from toonforge.env.hardware import GPUInfo as HardwareGPUInfo
from toonforge.env.hardware import HardwareInfo
from toonforge.library.recommender import VoiceRecommender
from toonforge.library.voices import VoiceService
from toonforge.providers.mock import write_mock_wav


def test_hosted_secret_sdk_getter_and_chain_edges(monkeypatch: pytest.MonkeyPatch) -> None:
    colab = ColabUserdataSecretSource(
        getter=lambda key: "colab-secret" if key == "PROVIDER_API_KEY" else None
    )
    assert colab.get("provider") == "colab-secret"
    assert ColabUserdataSecretSource(getter=lambda _key: None).get("provider") is None
    kaggle = KaggleSecretSource(getter=lambda key: "kaggle-secret" if key == "PROVIDER" else None)
    assert kaggle.get("provider") == "kaggle-secret"
    assert KaggleSecretSource(getter=lambda _key: None).get("provider") is None
    assert SecretSourceChain([]).get("provider") is None

    google = ModuleType("google")
    google.__path__ = []  # type: ignore[attr-defined]
    colab_module = ModuleType("google.colab")

    def userdata_get(key: str) -> str | None:
        if key == "PROVIDER_API_KEY":
            raise RuntimeError("not available")
        return "sdk-secret" if key == "PROVIDER" else None

    colab_module.userdata = SimpleNamespace(get=userdata_get)  # type: ignore[attr-defined]
    google.colab = colab_module  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.colab", colab_module)
    assert ColabUserdataSecretSource().get("provider") == "sdk-secret"

    real_import = builtins.__import__

    def fail_colab_import(name: str, *args: object, **kwargs: object):
        if name == "google.colab":
            raise ImportError("no Colab SDK")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fail_colab_import)
    assert ColabUserdataSecretSource().get("provider") is None


def test_kaggle_cli_secret_success_and_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(secret_sources.shutil, "which", lambda _name: "/fake/kaggle")
    responses = iter(
        [
            subprocess.CompletedProcess([], 1, stdout="", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="cli-secret\n", stderr=""),
        ]
    )
    monkeypatch.setattr(
        secret_sources.subprocess,
        "run",
        lambda *args, **kwargs: next(responses),
    )
    assert KaggleSecretSource().get("provider") == "cli-secret"

    def timeout(*args: object, **kwargs: object) -> None:
        raise subprocess.TimeoutExpired("kaggle", 10)

    monkeypatch.setattr(secret_sources.subprocess, "run", timeout)
    assert KaggleSecretSource().get("provider") is None

    def missing(*args: object, **kwargs: object) -> None:
        raise OSError("missing")

    monkeypatch.setattr(secret_sources.subprocess, "run", missing)
    assert KaggleSecretSource().get("provider") is None
    monkeypatch.setattr(secret_sources.shutil, "which", lambda _name: None)
    assert KaggleSecretSource().get("provider") is None


def test_ffmpeg_discovery_probe_and_subprocess_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    configured = tmp_path / "ffmpeg-custom"
    configured.write_bytes(b"fake")
    monkeypatch.setenv("TOONFORGE_FFMPEG", str(configured))
    assert ffmpeg.find_ffmpeg() == str(configured)
    monkeypatch.setenv("TOONFORGE_FFMPEG", str(tmp_path / "missing"))
    monkeypatch.setattr(
        ffmpeg.shutil, "which", lambda name: "/system/ffmpeg" if name == "ffmpeg" else None
    )
    assert ffmpeg.find_ffmpeg() == "/system/ffmpeg"
    monkeypatch.setattr(ffmpeg.shutil, "which", lambda _name: None)
    packaged = ModuleType("imageio_ffmpeg")
    packaged.get_ffmpeg_exe = lambda: "/packaged/ffmpeg"  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "imageio_ffmpeg", packaged)
    assert ffmpeg.find_ffmpeg() == "/packaged/ffmpeg"
    monkeypatch.setitem(sys.modules, "imageio_ffmpeg", None)
    with pytest.raises(FFmpegNotFoundError):
        ffmpeg.find_ffmpeg()

    monkeypatch.setattr(ffmpeg, "find_ffmpeg", lambda: "/fake/ffmpeg")
    monkeypatch.setattr(
        ffmpeg.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess([], 0, stdout="ok", stderr=""),
    )
    assert ffmpeg.run_ffmpeg(["-version"]).stdout == "ok"

    def timeout(*args: object, **kwargs: object) -> None:
        raise subprocess.TimeoutExpired("ffmpeg", 1)

    monkeypatch.setattr(ffmpeg.subprocess, "run", timeout)
    with pytest.raises(FFmpegNotFoundError, match="timed out"):
        ffmpeg.run_ffmpeg([])
    monkeypatch.setattr(
        ffmpeg.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess([], 1, stdout="", stderr="bad"),
    )
    with pytest.raises(FFmpegNotFoundError, match="FFmpeg failed"):
        ffmpeg.run_ffmpeg([])

    probe = tmp_path / "ffprobe"
    probe.write_bytes(b"fake")
    monkeypatch.setenv("TOONFORGE_FFPROBE", str(probe))
    assert ffmpeg.find_ffprobe() == str(probe)
    monkeypatch.delenv("TOONFORGE_FFPROBE")
    monkeypatch.setattr(
        ffmpeg.shutil, "which", lambda name: "/ffprobe" if name == "ffprobe" else None
    )
    assert ffmpeg.find_ffprobe() == "/ffprobe"
    monkeypatch.setattr(ffmpeg, "find_ffprobe", lambda: "/ffprobe")
    monkeypatch.setattr(
        ffmpeg.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess([], 0, stdout="1.25\n", stderr=""),
    )
    assert ffmpeg.probe_duration("input.wav") == 1.25
    monkeypatch.setattr(ffmpeg, "find_ffprobe", lambda: None)
    monkeypatch.setattr(
        ffmpeg,
        "run_ffmpeg",
        lambda _args: subprocess.CompletedProcess(
            [], 0, stdout="", stderr="Duration: 00:00:01.50, start: 0"
        ),
    )
    assert ffmpeg.probe_duration("input.wav") == 1.5
    monkeypatch.setattr(
        ffmpeg,
        "run_ffmpeg",
        lambda _args: subprocess.CompletedProcess([], 0, stdout="", stderr="no duration"),
    )
    with pytest.raises(FFmpegNotFoundError, match="Could not determine"):
        ffmpeg.probe_duration("input.wav")


def test_audio_and_visual_failure_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = write_mock_wav(tmp_path / "source.wav", seconds=0.1)
    with pytest.raises(FileNotFoundError):
        audio_apply.apply_chain(tmp_path / "missing.wav", EffectChain(), tmp_path / "out.wav")
    with pytest.raises(FileNotFoundError):
        audio_apply.apply_visual_chain(
            tmp_path / "missing.mp4", VisualEffectChain(), tmp_path / "out.mp4"
        )
    monkeypatch.setattr(audio_apply, "run_ffmpeg", lambda _args: None)
    with pytest.raises(RuntimeError, match="audio file"):
        audio_apply.apply_chain(source, EffectChain(), tmp_path / "empty.wav")
    with pytest.raises(RuntimeError, match="video file"):
        audio_apply.apply_visual_chain(source, VisualEffectChain(), tmp_path / "empty.mp4")

    def create_video(arguments: list[str]) -> subprocess.CompletedProcess[str]:
        Path(arguments[-1]).write_bytes(b"video")
        return subprocess.CompletedProcess(arguments, 0, stdout="", stderr="")

    monkeypatch.setattr(audio_apply, "run_ffmpeg", create_video)
    output = audio_apply.apply_visual_chain(
        source, VisualEffectChain(), tmp_path / "empty-chain.mp4"
    )
    assert output.read_bytes() == b"video"
    monkeypatch.setattr(
        audio_apply,
        "run_ffmpeg",
        lambda _args: subprocess.CompletedProcess([], 0, stdout="", stderr=""),
    )
    assert audio_apply.measure_loudness(source) == {
        "integrated_lufs": 0.0,
        "true_peak_dbfs": 0.0,
    }
    with pytest.raises(ValueError, match="empty"):
        chain_from_natural_language(object(), "  ")  # type: ignore[arg-type]


def test_doctor_gpu_disk_and_ffmpeg_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    hardware = HardwareInfo(
        platform="Test",
        ram_gb=2,
        disk_gb=2,
        internet=True,
        gpus=(HardwareGPUInfo(name="Test GPU", vram_gb=8),),
    )
    monkeypatch.setattr(doctor, "find_ffmpeg", lambda: "/ffmpeg")
    checks = {check.name: check for check in doctor.run_doctor(hardware)}
    assert checks["GPU"].status == "PASS"
    assert checks["Disk"].status == "WARN"
    assert checks["Internet"].status == "PASS"
    monkeypatch.setattr(
        doctor, "find_ffmpeg", lambda: (_ for _ in ()).throw(RuntimeError("missing"))
    )
    checks = {check.name: check for check in doctor.run_doctor(hardware)}
    assert checks["FFmpeg"].status == "FAIL"


def test_recommender_and_voice_edge_branches(series_env, repository, registry) -> None:
    user, series = series_env
    character = repository.update_character(
        user.id,
        series.id,
        repository.add_character(
            user.id,
            series.id,
            "Edge Character",
            languages=["hi"],
            gender="female",
            age_group="young",
            personality_traits=["cheerful"],
            visual_description="deep voice",
        ).id,
        {"visual_description": "deep voice"},
    )
    designs = [
        VoiceDesign(
            voice_id="matching",
            name="Bright deep",
            languages=["hi"],
            gender="female",
            age="young",
            description="cheerful deep",
            parameters={"tags": "not-a-list"},
        ),
        VoiceDesign(
            voice_id="other",
            name="Soft",
            languages=["en"],
            gender="male",
            age="adult",
            description="soft",
        ),
    ]
    recommender = VoiceRecommender()
    assert recommender.recommend(character, designs, count=0) == []
    suggestions = recommender.recommend(character, designs, count=2)
    assert len(suggestions) == 2
    assert recommender.recommend(character, designs, rejected_voice_ids={"matching"})

    voices = VoiceService(repository)
    candidate = voices.suggest(
        user.id, series.id, character.id, registry.get("mock-voice-catalog").list_voices(), count=1
    )[0]
    profile = voices.choose(user.id, series.id, candidate.id)
    with pytest.raises(ValidationError, match="chosen"):
        voices.reject(user.id, series.id, candidate.id)
    with pytest.raises(ValidationError, match="pending"):
        voices.choose(user.id, series.id, candidate.id)
    cloned = profile.model_copy(update={"id": "cloned-edge", "cloned": True})
    with pytest.raises(ValidationError, match="consent"):
        voices.create_cloned_profile(user.id, series.id, cloned)
