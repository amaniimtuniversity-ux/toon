from __future__ import annotations

import json
import wave
from pathlib import Path

import pytest

from toonforge.audio_fx.apply import apply_chain, apply_visual_chain, measure_loudness
from toonforge.core.errors import EffectValidationError, NotFoundError
from toonforge.core.ffmpeg import probe_duration
from toonforge.core.models import (
    EffectChain,
    EffectNode,
    EffectPreset,
    EffectType,
    Episode,
    LicenseRecord,
    ProvenanceRecord,
    SeriesBible,
    VisualEffectChain,
    VisualEffectNode,
    VisualEffectType,
)
from toonforge.jobs.engine import JobEngine
from toonforge.jobs.episode import build_mock_episode_pipeline
from toonforge.library.bundle import SeriesBundleService
from toonforge.library.media import MediaLibrary
from toonforge.library.repository import LibraryRepository
from toonforge.library.resolver import EntityResolver
from toonforge.library.voices import VoiceService
from toonforge.providers.mock import write_mock_wav
from toonforge.storage.workspace import Workspace


def _series(repository, accounts):
    user = accounts.register("media-user", "abcdefghijkl1")
    series = repository.create_series(user.id, "Media Show", SeriesBible(title="Media Show"))
    return user, series


def _provenance(model: str = "mock-sfx-v1") -> ProvenanceRecord:
    return ProvenanceRecord(
        provider="mock",
        model=model,
        license=LicenseRecord(
            identifier="CC0",
            name="CC0",
            commercial_ok=True,
            attribution_required=False,
            verification="verified",
        ),
    )


def test_sfx_music_provenance_bundle_roundtrip(
    workspace, repository, accounts, tmp_path: Path
) -> None:
    user, series = _series(repository, accounts)
    library = MediaLibrary(repository)
    sfx_data = write_mock_wav(tmp_path / "sfx-source.wav", seconds=0.2).read_bytes()
    music_data = write_mock_wav(tmp_path / "music-source.wav", seconds=0.2).read_bytes()
    sfx = library.add_sfx(user.id, series.id, "Door", sfx_data, provenance=_provenance())
    music = library.add_music(
        user.id, series.id, "Theme", music_data, provenance=_provenance("mock-music-v1")
    )
    assert sfx.library == "sfx" and music.library == "music"
    assert library.list_sfx(user.id, series.id)[0].id == sfx.id
    assert library.list_music(user.id, series.id)[0].id == music.id
    assert library.load(sfx) == sfx_data
    assert sfx.license is not None and sfx.license.identifier == "CC0"

    destination = tmp_path / "media.toonseries"
    SeriesBundleService(repository).export(user.id, series.id, destination)
    imported_workspace = Workspace(tmp_path / "imported").ensure()
    imported_repository = LibraryRepository(imported_workspace)
    imported_series = SeriesBundleService(imported_repository).import_bundle(user.id, destination)
    imported_library = MediaLibrary(imported_repository)
    imported_sfx = imported_library.get(user.id, imported_series.id, sfx.id, "sfx")
    assert imported_library.load(imported_sfx) == sfx_data
    assert imported_sfx.provenance.model == "mock-sfx-v1"


@pytest.mark.ffmpeg
def test_sfx_processing_creates_derived_asset(
    workspace, repository, accounts, tmp_path: Path
) -> None:
    user, series = _series(repository, accounts)
    library = MediaLibrary(repository)
    source = library.add_sfx(
        user.id,
        series.id,
        "Door",
        write_mock_wav(tmp_path / "source.wav", seconds=0.2).read_bytes(),
        provenance=_provenance(),
    )
    derived = library.process_sfx(
        user.id,
        series.id,
        source.id,
        chain=EffectChain(nodes=[EffectNode(kind=EffectType.VOLUME, parameters={"gain_db": -3})]),
        name="Door quiet",
        provenance=_provenance("mock-sfx-processing-v1"),
    )
    assert derived.id != source.id
    assert derived.provenance.model == "mock-sfx-processing-v1"
    processed_path = tmp_path / "processed.wav"
    processed_path.write_bytes(library.load(derived))
    assert probe_duration(processed_path) > 0


def _episode(repository, workspace, registry, user, series, episode_id: str):
    resolved = EntityResolver(repository).resolve(user.id, series.id, "Chintu")
    assert resolved.context is not None
    episode = Episode(
        id=episode_id,
        user_id=user.id,
        series_id=series.id,
        name=episode_id,
        prompt="Chintu",
        resolved_context=resolved.context,
        entity_versions=resolved.context.pinned_versions,
    )
    repository.create_episode(episode)
    engine = JobEngine(workspace, repository, registry)
    engine.register_pipeline(build_mock_episode_pipeline(workspace, repository, registry))
    engine.create_job(
        episode.id,
        user.id,
        series.id,
        inputs={
            "resolved_context": resolved.context.model_dump(mode="json"),
            "prompt": "Chintu",
            "context_hash": "pinning-test",
        },
    )
    return episode, engine


def test_rerender_stays_pinned_and_use_latest_resolves(
    workspace, repository, registry, accounts
) -> None:
    user, series = _series(repository, accounts)
    character = repository.add_character(
        user.id, series.id, "Chintu", visual_description="version one"
    )
    _episode_obj, engine = _episode(repository, workspace, registry, user, series, "ep_pin")
    assert engine.run(user.id, series.id, "ep_pin").status == "completed"
    updated = repository.update_character(
        user.id, series.id, character.id, {"visual_description": "version two"}
    )
    # Even stale job inputs cannot silently replace the episode's frozen context.
    stale = engine.load_job(user.id, series.id, "ep_pin")
    current = EntityResolver(repository).resolve(user.id, series.id, "Chintu")
    assert current.context is not None
    stale.inputs["resolved_context"] = current.context.model_dump(mode="json")
    engine._save_job(stale)
    assert engine.run(user.id, series.id, "ep_pin").status == "completed"
    pinned = repository.get_episode(user.id, series.id, "ep_pin")
    assert pinned.resolved_context.characters[0].visual_description == "version one"
    assert pinned.entity_versions[f"character:{character.id}"] == character.current_version

    assert engine.run(user.id, series.id, "ep_pin", use_latest=True).status == "completed"
    latest = repository.get_episode(user.id, series.id, "ep_pin")
    assert latest.resolved_context.characters[0].visual_description == "version two"
    assert latest.entity_versions[f"character:{character.id}"] == updated.current_version
    script = json.loads(
        (workspace.episode_dir(user.id, series.id, "ep_pin") / "script/script.json").read_text()
    )
    assert script["context_characters"][0]["version"] == updated.current_version


def test_voice_default_effect_chain_is_validated_and_applied(
    workspace, repository, registry, accounts, tmp_path: Path
) -> None:
    user, series = _series(repository, accounts)
    character = repository.add_character(user.id, series.id, "Chintu")
    preset = EffectPreset(
        id="preset-volume",
        series_id=series.id,
        name="Quiet",
        chain=EffectChain(nodes=[EffectNode(kind=EffectType.VOLUME, parameters={"gain_db": -6})]),
    )
    repository.add_effect_preset(user.id, series.id, preset)
    voices = VoiceService(repository)
    candidate = voices.suggest(
        user.id, series.id, character.id, registry.get("mock-voice-catalog").list_voices(), count=1
    )[0]
    voice = voices.choose(user.id, series.id, candidate.id, default_effect_chain_id=preset.id)
    assert voice.default_effect_chain_id == preset.id
    with pytest.raises(NotFoundError):
        repository.update_voice_profile(
            user.id,
            series.id,
            voice.id,
            {"default_effect_chain_id": "missing-preset"},
        )
    _episode_obj, engine = _episode(repository, workspace, registry, user, series, "ep_voice_fx")
    assert engine.run(user.id, series.id, "ep_voice_fx").status == "completed"
    manifest = json.loads(
        (
            workspace.episode_dir(user.id, series.id, "ep_voice_fx") / "audio/voice_manifest.json"
        ).read_text()
    )
    assert manifest["clips"][0]["effect_preset_id"] == preset.id
    clip = workspace.episode_dir(user.id, series.id, "ep_voice_fx") / manifest["clips"][0]["path"]
    assert clip.exists() and clip.stat().st_size > 44


@pytest.mark.ffmpeg
def test_audio_duration_pcm_peak_and_ebur128_acceptance(tmp_path: Path) -> None:
    source = write_mock_wav(tmp_path / "hot-input.wav", seconds=0.4, amplitude=0.9)
    output = apply_chain(
        source,
        EffectChain(nodes=[EffectNode(kind=EffectType.VOLUME, parameters={"gain_db": 20})]),
        tmp_path / "hot-output.wav",
    )
    assert abs(probe_duration(source) - probe_duration(output)) < 0.05
    with wave.open(str(output), "rb") as audio:
        frames = audio.readframes(audio.getnframes())
    peaks = [
        abs(int.from_bytes(frames[index : index + 2], "little", signed=True))
        for index in range(0, len(frames), 2)
    ]
    assert max(peaks) <= int(32767 * 0.95)
    loudness = measure_loudness(output)
    assert loudness["integrated_lufs"] < 0
    assert loudness["true_peak_dbfs"] <= 0


@pytest.mark.ffmpeg
def test_visual_effect_edges_and_real_application(registry, tmp_path: Path) -> None:
    source = registry.get("mock-video").generate(
        "visual test", tmp_path / "source.mp4", duration=0.3
    )
    chain = VisualEffectChain(
        nodes=[
            VisualEffectNode(kind=VisualEffectType.FADE, parameters={"duration": 0.1}),
            VisualEffectNode(kind=VisualEffectType.COLOR_GRADE, parameters={"saturation": 1.2}),
        ]
    )
    output = apply_visual_chain(source, chain, tmp_path / "output.mp4")
    assert output.exists() and probe_duration(output) > 0
    with pytest.raises(EffectValidationError):
        apply_visual_chain(
            source,
            VisualEffectChain(
                nodes=[
                    VisualEffectNode(
                        kind=VisualEffectType.FADE, parameters={"duration": float("nan")}
                    )
                ]
            ),
            tmp_path / "invalid.mp4",
        )
    clamped = __import__(
        "toonforge.audio_fx.validator", fromlist=["validate_visual_chain"]
    ).validate_visual_chain(
        VisualEffectChain(
            nodes=[VisualEffectNode(kind=VisualEffectType.ZOOM, parameters={"amount": 99})]
        ),
        clamp=True,
    )
    assert clamped.nodes[0].parameters["amount"] == 3
