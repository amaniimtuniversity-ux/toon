"""Reusable capability contract checks for mock and future provider registries.

The suite is deliberately independent of pytest.  Call it with any
``ProviderRegistry`` and a writable output directory; it returns one result per
provider capability and raises ``ContractViolation`` on the first mismatch.
"""

from __future__ import annotations

import wave
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jsonschema  # type: ignore[import-untyped]

from toonforge.core.models import (
    AlignmentSegment,
    Capability,
    DialogueLine,
    TranscriptSegment,
    VoiceDesign,
    VoiceProfile,
)
from toonforge.providers.registry import ProviderRegistry


class ContractViolation(RuntimeError):
    """Raised when a provider does not satisfy its declared capability contract."""


@dataclass(frozen=True)
class ProviderContractResult:
    "Public contract for ProviderContractResult."

    provider: str
    capability: Capability
    detail: str


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ContractViolation(message)


def _file(value: Any, *, minimum: int = 1) -> Path:
    path = Path(value)
    _require(path.is_file(), f"Provider did not create a file: {path}")
    _require(path.stat().st_size >= minimum, f"Provider output is empty or too small: {path}")
    return path


def _write_contract_audio(path: Path) -> Path:
    """Write a tiny PCM fixture without invoking any provider."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(b"\x00\x00" * 1600)
    return path


class ProviderContractSuite:
    """Exercise every capability declared by every provider in a registry."""

    def __init__(self, registry: ProviderRegistry) -> None:
        self.registry = registry

    def run(
        self,
        output_dir: Path,
        *,
        text_schema: Mapping[str, Any] | None = None,
        dialogue: Sequence[DialogueLine] | None = None,
    ) -> list[ProviderContractResult]:
        "Perform the run operation."
        schema = text_schema or {
            "type": "object",
            "properties": {"title": {"type": "string"}},
            "required": ["title"],
        }
        lines = list(dialogue or [DialogueLine(speaker="Contract", text="hello")])
        results: list[ProviderContractResult] = []
        for spec in self.registry.list():
            provider = self.registry.get(spec.name)
            for capability in sorted(spec.capabilities, key=lambda item: item.value):
                target = output_dir / spec.name
                target.mkdir(parents=True, exist_ok=True)
                detail = self._exercise(capability, provider, target, schema, lines)
                results.append(ProviderContractResult(spec.name, capability, detail))
        return results

    def _exercise(
        self,
        capability: Capability,
        provider: Any,
        target: Path,
        schema: Mapping[str, Any],
        lines: Sequence[DialogueLine],
    ) -> str:
        if capability == Capability.TEXT:
            value = provider.generate_text("contract", schema, seed=5)
            _require(isinstance(value, dict), "Text provider must return an object")
            jsonschema.validate(value, schema)
            return "schema-valid object"
        if capability == Capability.TTS:
            voice = VoiceProfile(id="contract-voice", series_id="contract-series", name="Contract")
            path = _file(provider.synthesize("hello", voice, target / "voice.wav"), minimum=44)
            return str(path)
        if capability == Capability.VOICE_DESIGN:
            designs = provider.design("warm", languages=("en",), count=2, output_dir=target)
            _require(1 <= len(designs) <= 2, "Voice design count is outside the contract")
            for value in designs:
                design = VoiceDesign.model_validate(value)
                if design.sample_audio_path:
                    _file(design.sample_audio_path, minimum=44)
            return f"{len(designs)} validated designs"
        if capability == Capability.VOICE_CATALOG:
            designs = [VoiceDesign.model_validate(value) for value in provider.list_voices()]
            _require(bool(designs), "Voice catalog must not be empty")
            return f"{len(designs)} validated designs"
        if capability == Capability.IMAGE:
            path = _file(provider.generate("contract", target / "image.png", seed=4, size=(32, 32)))
            _require(path.read_bytes().startswith(b"\x89PNG"), "Image output is not PNG")
            return str(path)
        if capability == Capability.VIDEO:
            path = _file(provider.generate("contract", target / "video.mp4", duration=0.2))
            return str(path)
        if capability in {Capability.MUSIC, Capability.SFX}:
            suffix = "music.wav" if capability == Capability.MUSIC else "sfx.wav"
            path = _file(provider.generate("contract", target / suffix, duration=0.2), minimum=44)
            return str(path)
        if capability in {Capability.TRANSCRIBE, Capability.ALIGN}:
            audio = _write_contract_audio(target / "contract-input.wav")
            if capability == Capability.TRANSCRIBE:
                values = provider.transcribe(audio)
                segments = [TranscriptSegment.model_validate(value) for value in values]
                _require(bool(segments), "Transcriber returned no segments")
                return f"{len(segments)} validated transcript segments"
            values = provider.align(audio, lines)
            alignment_segments = [AlignmentSegment.model_validate(value) for value in values]
            _require(bool(alignment_segments), "Aligner returned no segments")
            return f"{len(alignment_segments)} validated alignment segments"
        if capability == Capability.EMBED:
            vectors = provider.embed(["a", "b"])
            _require(len(vectors) == 2, "Embedder must return one vector per input")
            for vector in vectors:
                _require(bool(vector), "Embedding vectors must not be empty")
                _require(
                    all(isinstance(value, (int, float)) for value in vector),
                    "Embedding values must be numeric",
                )
            return "two numeric embeddings"
        raise ContractViolation(f"Unsupported capability: {capability}")


def run_provider_contract_suite(
    registry: ProviderRegistry,
    output_dir: Path,
    **kwargs: Any,
) -> list[ProviderContractResult]:
    """Functional convenience wrapper around :class:`ProviderContractSuite`."""
    return ProviderContractSuite(registry).run(output_dir, **kwargs)
