from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from toonforge.core.models import (
    Capability,
    DialogueLine,
    ProviderKind,
    ProviderSpec,
    VoiceProfile,
)
from toonforge.providers.contract import ProviderContractSuite
from toonforge.providers.mock import build_mock_registry
from toonforge.providers.registry import ProviderRegistry

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.fixture
def mock_registry() -> ProviderRegistry:
    registry = ProviderRegistry()
    build_mock_registry(registry)
    return registry


def test_every_mock_capability_has_a_contract(mock_registry: ProviderRegistry) -> None:
    assert {cap for spec in mock_registry.list() for cap in spec.capabilities} == set(Capability)
    for spec in mock_registry.list():
        assert mock_registry.get(spec.name) is not None


def test_text_tts_image_video_audio_and_embeddings(
    mock_registry: ProviderRegistry, tmp_path: Path
) -> None:
    text = mock_registry.get("mock-text").generate_text(
        "hello",
        {"type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"]},
    )
    assert isinstance(text["title"], str)
    voice = VoiceProfile(id="v", series_id="s", name="Voice")
    wav = mock_registry.get("mock-tts").synthesize("hello", voice, tmp_path / "voice.wav")
    assert wav.exists() and wav.stat().st_size > 44
    image = mock_registry.get("mock-image").generate(
        "hello", tmp_path / "image.png", seed=4, size=(32, 32)
    )
    assert image.read_bytes().startswith(b"\x89PNG")
    video = mock_registry.get("mock-video").generate("hello", tmp_path / "video.mp4", duration=0.2)
    assert video.exists() and video.stat().st_size > 100
    music = mock_registry.get("mock-music").generate("hello", tmp_path / "music.wav", duration=0.2)
    sfx = mock_registry.get("mock-sfx").generate("hello", tmp_path / "sfx.wav", duration=0.2)
    assert music.exists() and sfx.exists()
    transcript = mock_registry.get("mock-transcribe").transcribe(wav)
    aligned = mock_registry.get("mock-align").align(wav, [DialogueLine(speaker="A", text="hello")])
    assert transcript[0].text and aligned[0].text == "hello"
    vectors = mock_registry.get("mock-embed").embed(["a", "b"])
    assert len(vectors) == 2 and len(vectors[0]) == 8
    designs = mock_registry.get("mock-voice-design").design("warm", count=2, output_dir=tmp_path)
    assert len(designs) == 2 and all(Path(d.sample_audio_path).exists() for d in designs)
    assert mock_registry.get("mock-voice-catalog").list_voices()


def test_reusable_contract_suite_covers_mocks_and_future_provider(tmp_path: Path) -> None:
    schema = json.loads((FIXTURES / "provider_text_schema.json").read_text(encoding="utf-8"))
    dialogue = [
        DialogueLine.model_validate(value)
        for value in json.loads((FIXTURES / "dialogue.json").read_text(encoding="utf-8"))
    ]
    registry = ProviderRegistry()
    build_mock_registry(registry)
    results = ProviderContractSuite(registry).run(
        tmp_path / "mocks", text_schema=schema, dialogue=dialogue
    )
    assert {result.capability for result in results} == set(Capability)
    assert len(results) == len(Capability)

    class FutureTextProvider:
        def generate_text(
            self,
            prompt: str,
            schema: dict[str, Any],
            *,
            context: object = None,
            seed: int | None = None,
        ) -> dict[str, Any]:
            del prompt, context, seed
            return {"title": "Future provider contract"}

    future = ProviderRegistry()
    future.register_instance(
        ProviderSpec(
            name="future-text",
            capabilities=[Capability.TEXT],
            kind=ProviderKind.API,
        ),
        FutureTextProvider(),
    )
    future_results = ProviderContractSuite(future).run(
        tmp_path / "future", text_schema=schema, dialogue=dialogue
    )
    assert len(future_results) == 1
    assert future_results[0].provider == "future-text"
    assert future_results[0].capability == Capability.TEXT
