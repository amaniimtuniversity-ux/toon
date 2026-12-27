"""Deterministic offline providers and capability adapters.

The mock implementation produces real PNG, WAV, MP4, JSON, transcript,
alignment, and embedding outputs.  Separate adapters are necessary because
image/video/music/sfx contracts all use a method named ``generate`` with
different signatures.
"""

from __future__ import annotations

import hashlib
import math
import struct
import tempfile
import wave
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import jsonschema  # type: ignore[import-untyped]
from PIL import Image, ImageDraw

from toonforge.core.errors import ValidationError
from toonforge.core.ffmpeg import run_ffmpeg
from toonforge.core.models import (
    AlignmentSegment,
    Capability,
    CostTier,
    DialogueLine,
    LicenseCategory,
    LicenseRecord,
    ProviderKind,
    ProviderResources,
    ProviderSpec,
    QualityTier,
    TranscriptSegment,
    VoiceDesign,
    VoiceProfile,
)
from toonforge.providers.base import (
    Aligner,
    Embedder,
    ImageGenerator,
    MusicGenerator,
    SoundEffectGenerator,
    SpeechSynthesizer,
    TextGenerator,
    Transcriber,
    VideoGenerator,
    VoiceCatalog,
    VoiceDesigner,
)


def _seed(value: str, seed: int | None) -> int:
    return (
        seed
        if seed is not None
        else int.from_bytes(hashlib.sha256(value.encode()).digest()[:8], "big")
    ) % (2**31)


def write_mock_wav(
    path: Path, *, seconds: float, frequency: float = 440.0, amplitude: float = 0.18
) -> Path:
    """Write a quiet, faded PCM WAV with a deterministic duration."""
    path.parent.mkdir(parents=True, exist_ok=True)
    rate = 16000
    frames = max(1, int(rate * max(0.05, seconds)))
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        data = bytearray()
        for index in range(frames):
            fade = min(1.0, index / 100, (frames - index) / 100)
            sample = int(
                32767 * amplitude * fade * math.sin(2 * math.pi * frequency * index / rate)
            )
            data.extend(struct.pack("<h", sample))
        output.writeframes(data)
    return path


def _schema_string(schema: Mapping[str, Any], prompt: str) -> str:
    """Build a string within common JSON Schema length/format constraints."""
    if schema.get("format") == "uri":
        value = "https://example.invalid/mock"
    else:
        value = f"Mock {prompt[:80]}".strip() or "Mock output"
    minimum = int(schema.get("minLength", 0))
    maximum = schema.get("maxLength")
    if minimum < 0 or (maximum is not None and int(maximum) < minimum):
        raise ValidationError("Schema has impossible string length constraints")
    if len(value) < minimum:
        value += "x" * (minimum - len(value))
    if maximum is not None:
        value = value[: int(maximum)]
    return value


def _schema_number(schema: Mapping[str, Any], *, integer: bool) -> int | float:
    """Build a number within inclusive/exclusive and integer bounds."""
    minimum: float = float(schema.get("minimum", 1 if integer else 1.0))
    exclusive_minimum = schema.get("exclusiveMinimum")
    if isinstance(exclusive_minimum, (int, float)) and not isinstance(exclusive_minimum, bool):
        minimum = max(minimum, float(exclusive_minimum) + (1 if integer else 1e-9))
    maximum_value = schema.get("maximum")
    exclusive_maximum = schema.get("exclusiveMaximum")
    if isinstance(exclusive_maximum, (int, float)) and not isinstance(exclusive_maximum, bool):
        maximum_value = (
            float(exclusive_maximum) - (1 if integer else 1e-9)
            if maximum_value is None
            else min(float(maximum_value), float(exclusive_maximum) - (1 if integer else 1e-9))
        )
    maximum = float(maximum_value) if maximum_value is not None else minimum + 100
    if integer:
        value: int | float = math.ceil(minimum)
        if value > maximum:
            value = math.floor(maximum)
    else:
        value = float(min(minimum, maximum))
    if (integer and value > maximum) or (not integer and value > maximum):
        raise ValidationError("Schema has impossible numeric constraints")
    return value


def schema_value(schema: Mapping[str, Any], prompt: str, depth: int = 0) -> Any:
    """Create a deterministic value and let the final JSON Schema validator check it.

    The generator deliberately supports common schema constructs and fails closed
    for contradictory or unsupported constraints instead of returning bad output.
    """
    if depth > 8:
        raise ValidationError("Schema is too deeply nested")
    if "const" in schema:
        return schema["const"]
    if schema.get("enum"):
        return schema["enum"][0]
    for keyword in ("oneOf", "anyOf"):
        if schema.get(keyword):
            return schema_value(schema[keyword][0], prompt, depth + 1)
    if schema.get("allOf"):
        return schema_value(schema["allOf"][0], prompt, depth + 1)
    schema_type = schema.get("type")
    if isinstance(schema_type, list):
        schema_type = next((item for item in schema_type if item != "null"), "string")
    if schema_type == "object" or "properties" in schema:
        properties = schema.get("properties", {})
        if not isinstance(properties, dict):
            raise ValidationError("Object properties must be a mapping")
        required = set(schema.get("required", []))
        result: dict[str, Any] = {}
        for key, value_schema in properties.items():
            result[key] = schema_value(value_schema, prompt, depth + 1)
        additional = schema.get("additionalProperties", True)
        for key in sorted(required - set(properties)):
            if additional is False:
                raise ValidationError(f"Required property {key!r} is not allowed")
            result[key] = schema_value(
                additional if isinstance(additional, Mapping) else {}, prompt, depth + 1
            )
        return result
    if schema_type == "array":
        minimum = int(schema.get("minItems", 0))
        maximum_value = schema.get("maxItems")
        maximum = int(maximum_value) if maximum_value is not None else None
        count = max(minimum, 1 if maximum != 0 else 0)
        if maximum is not None:
            count = min(count, maximum)
        if count < minimum:
            raise ValidationError("Schema has impossible array item constraints")
        items = schema.get("items", {"type": "string"})
        values = []
        for index in range(count):
            item_schema = items[index] if isinstance(items, list) and index < len(items) else items
            if not isinstance(item_schema, Mapping):
                item_schema = {}
            values.append(schema_value(item_schema, f"{prompt} {index}", depth + 1))
        return values
    if schema_type == "integer":
        return _schema_number(schema, integer=True)
    if schema_type == "number":
        return _schema_number(schema, integer=False)
    if schema_type == "boolean":
        return True
    if schema_type == "null":
        return None
    return _schema_string(schema, prompt)


def validate_mock_text(value: dict[str, Any], schema: Mapping[str, Any]) -> dict[str, Any]:
    """Validate mock structured output against the exact requested schema."""
    try:
        validator_class = jsonschema.validators.validator_for(schema)
        validator_class.check_schema(schema)
        validator = validator_class(schema)
        errors = sorted(validator.iter_errors(value), key=lambda error: list(error.absolute_path))
        if errors:
            error = errors[0]
            location = ".".join(str(part) for part in error.absolute_path) or "<root>"
            raise ValidationError(
                f"Mock text output failed JSON Schema at {location}: {error.message}"
            )
    except jsonschema.exceptions.SchemaError as exc:
        raise ValidationError(f"Invalid JSON Schema for mock text: {exc.message}") from exc
    return value


class MockProvider:
    """Deterministic implementation shared by the capability adapters."""

    spec = ProviderSpec(
        name="mock",
        display_name="Deterministic offline mock",
        capabilities=list(Capability),
        kind=ProviderKind.MOCK,
        version="mock-v1",
        resources=ProviderResources(),
        quality_tier=QualityTier.DRAFT,
        cost_tier=CostTier.FREE,
        supported_languages=["en", "hi"],
        license=LicenseRecord(
            identifier=LicenseCategory.APACHE_2_0.value,
            name="Apache-2.0",
            commercial_ok=True,
            verification="verified",
        ),
    )

    def generate_text(
        self,
        prompt: str,
        schema: Mapping[str, Any],
        *,
        context: object = None,
        seed: int | None = None,
    ) -> dict[str, Any]:
        "Perform the generate text operation."
        del context, seed
        if schema.get("title") == "effect-chain":
            request = prompt.casefold()
            if "robot" in request or "tunnel" in request:
                nodes = [
                    {"kind": "ring_mod", "parameters": {"frequency_hz": 30, "depth": 0.8}},
                    {"kind": "reverb", "parameters": {"delay_ms": 60, "decay": 0.3}},
                ]
            elif "radio" in request or "walkie" in request:
                nodes = [{"kind": "radio", "parameters": {}}]
            else:
                nodes = [{"kind": "volume", "parameters": {"gain_db": -6}}]
            value: Any = {"nodes": nodes}
        else:
            value = schema_value(schema, prompt)
        if not isinstance(value, dict):
            raise ValidationError("Text provider schema root must produce an object")
        return validate_mock_text(value, schema)

    def synthesize(self, text: str, voice: VoiceProfile, output_path: Path) -> Path:
        "Perform the synthesize operation."
        frequency = 220 + (_seed(voice.voice_id, voice.seed) % 500)
        return write_mock_wav(
            output_path, seconds=max(0.15, len(text) * 0.035), frequency=frequency
        )

    def design(
        self,
        prompt: str,
        *,
        languages: Sequence[str] = ("en",),
        count: int = 3,
        output_dir: Path | None = None,
    ) -> list[VoiceDesign]:
        "Perform the design operation."
        del prompt
        directory = output_dir or Path(tempfile.gettempdir()) / "toonforge-voice-samples"
        descriptors = [
            ("Warm narrator", "warm", "adult", "unspecified", 330),
            ("Bright companion", "bright", "young", "feminine", 520),
            ("Deep storyteller", "deep", "adult", "masculine", 180),
        ]
        designs: list[VoiceDesign] = []
        for index, (name, timbre, age, gender, frequency) in enumerate(
            descriptors[: max(1, min(count, 3))]
        ):
            sample = directory / f"mock-{index}.wav"
            write_mock_wav(sample, seconds=0.5, frequency=frequency)
            designs.append(
                VoiceDesign(
                    name=name,
                    voice_id=f"mock-{timbre}",
                    languages=list(languages),
                    age=age,
                    gender=gender,
                    description=f"{timbre}, clear deterministic mock voice",
                    parameters={"timbre": timbre, "frequency": frequency, "tags": [timbre]},
                    sample_audio_path=str(sample),
                )
            )
        return designs

    def list_voices(self) -> list[VoiceDesign]:
        "Return voices."
        return self.design("catalog", count=3)

    def generate_image(
        self,
        prompt: str,
        output_path: Path,
        *,
        seed: int | None = None,
        reference_images: Sequence[Path] = (),
        size: tuple[int, int] = (512, 512),
    ) -> Path:
        "Perform the generate image operation."
        del reference_images
        value = _seed(prompt, seed)
        width, height = size
        image = Image.new(
            "RGB",
            (width, height),
            ((value >> 16) % 180 + 40, (value >> 8) % 180 + 40, value % 180 + 40),
        )
        draw = ImageDraw.Draw(image)
        draw.rectangle((10, 10, width - 10, height - 10), outline=(255, 255, 255), width=3)
        draw.text((20, 20), f"ToonForge {value % 100000}", fill=(255, 255, 255))
        output_path.parent.mkdir(parents=True, exist_ok=True)
        image.save(output_path, format="PNG")
        return output_path

    def generate_video(
        self, prompt: str, output_path: Path, *, seed: int | None = None, duration: float = 2.0
    ) -> Path:
        "Perform the generate video operation."
        value = _seed(prompt, seed)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        color = f"0x{value % 0xFFFFFF:06x}"
        run_ffmpeg(
            [
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"color=c={color}:s=160x120:d={max(0.1, duration):.3f}",
                "-c:v",
                "mpeg4",
                "-pix_fmt",
                "yuv420p",
                str(output_path),
            ]
        )
        return output_path

    def generate_music(
        self, prompt: str, output_path: Path, *, duration: float = 10.0, seed: int | None = None
    ) -> Path:
        "Perform the generate music operation."
        return write_mock_wav(
            output_path, seconds=duration, frequency=220 + _seed(prompt, seed) % 220
        )

    def generate_sfx(
        self, prompt: str, output_path: Path, *, duration: float = 2.0, seed: int | None = None
    ) -> Path:
        "Perform the generate sfx operation."
        return write_mock_wav(
            output_path, seconds=duration, frequency=800 + _seed(prompt, seed) % 800, amplitude=0.1
        )

    def transcribe(self, audio_path: Path) -> list[TranscriptSegment]:
        "Perform the transcribe operation."
        try:
            with wave.open(str(audio_path), "rb") as audio:
                duration = audio.getnframes() / audio.getframerate()
        except (wave.Error, OSError):
            duration = 1.0
        return [TranscriptSegment(start=0.0, end=duration, text="Mock transcript")]

    def align(self, audio_path: Path, lines: Sequence[DialogueLine]) -> list[AlignmentSegment]:
        "Perform the align operation."
        del audio_path
        if not lines:
            return []
        step = 1.0 / len(lines)
        return [
            AlignmentSegment(
                speaker=line.speaker, text=line.text, start=index * step, end=(index + 1) * step
            )
            for index, line in enumerate(lines)
        ]

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        "Perform the embed operation."
        return [
            [byte / 255.0 for byte in hashlib.sha256(text.encode()).digest()[:8]] for text in texts
        ]


class _Adapter:
    def __init__(self, delegate: MockProvider) -> None:
        self.delegate = delegate


class MockTextProvider(_Adapter, TextGenerator):
    "Public contract for MockTextProvider."

    def generate_text(
        self, prompt: str, schema: Mapping[str, Any], **kwargs: Any
    ) -> dict[str, Any]:
        "Perform the generate text operation."
        return self.delegate.generate_text(prompt, schema, **kwargs)


class MockSpeechProvider(_Adapter, SpeechSynthesizer):
    "Public contract for MockSpeechProvider."

    def synthesize(self, text: str, voice: VoiceProfile, output_path: Path) -> Path:
        "Perform the synthesize operation."
        return self.delegate.synthesize(text, voice, output_path)


class MockVoiceDesignProvider(_Adapter, VoiceDesigner):
    "Public contract for MockVoiceDesignProvider."

    def design(self, prompt: str, **kwargs: Any) -> list[VoiceDesign]:
        "Perform the design operation."
        return self.delegate.design(prompt, **kwargs)


class MockVoiceCatalogProvider(_Adapter, VoiceCatalog):
    "Public contract for MockVoiceCatalogProvider."

    def list_voices(self) -> list[VoiceDesign]:
        "Return voices."
        return self.delegate.list_voices()


class MockImageProvider(_Adapter, ImageGenerator):
    "Public contract for MockImageProvider."

    def generate(self, prompt: str, output_path: Path, **kwargs: Any) -> Path:
        "Perform the generate operation."
        return self.delegate.generate_image(prompt, output_path, **kwargs)


class MockVideoProvider(_Adapter, VideoGenerator):
    "Public contract for MockVideoProvider."

    def generate(self, prompt: str, output_path: Path, **kwargs: Any) -> Path:
        "Perform the generate operation."
        return self.delegate.generate_video(prompt, output_path, **kwargs)


class MockMusicProvider(_Adapter, MusicGenerator):
    "Public contract for MockMusicProvider."

    def generate(self, prompt: str, output_path: Path, **kwargs: Any) -> Path:
        "Perform the generate operation."
        return self.delegate.generate_music(prompt, output_path, **kwargs)


class MockSFXProvider(_Adapter, SoundEffectGenerator):
    "Public contract for MockSFXProvider."

    def generate(self, prompt: str, output_path: Path, **kwargs: Any) -> Path:
        "Perform the generate operation."
        return self.delegate.generate_sfx(prompt, output_path, **kwargs)


class MockTranscriberProvider(_Adapter, Transcriber):
    "Public contract for MockTranscriberProvider."

    def transcribe(self, audio_path: Path) -> list[TranscriptSegment]:
        "Perform the transcribe operation."
        return self.delegate.transcribe(audio_path)


class MockAlignerProvider(_Adapter, Aligner):
    "Public contract for MockAlignerProvider."

    def align(self, audio_path: Path, lines: Sequence[DialogueLine]) -> list[AlignmentSegment]:
        "Perform the align operation."
        return self.delegate.align(audio_path, lines)


class MockEmbedderProvider(_Adapter, Embedder):
    "Public contract for MockEmbedderProvider."

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        "Perform the embed operation."
        return self.delegate.embed(texts)


def build_mock_registry(registry: object) -> None:
    """Register independent mock providers for every capability."""
    delegate = MockProvider()
    adapters = [
        (Capability.TEXT, "mock-text", MockTextProvider(delegate)),
        (Capability.TTS, "mock-tts", MockSpeechProvider(delegate)),
        (Capability.VOICE_DESIGN, "mock-voice-design", MockVoiceDesignProvider(delegate)),
        (Capability.VOICE_CATALOG, "mock-voice-catalog", MockVoiceCatalogProvider(delegate)),
        (Capability.IMAGE, "mock-image", MockImageProvider(delegate)),
        (Capability.VIDEO, "mock-video", MockVideoProvider(delegate)),
        (Capability.MUSIC, "mock-music", MockMusicProvider(delegate)),
        (Capability.SFX, "mock-sfx", MockSFXProvider(delegate)),
        (Capability.TRANSCRIBE, "mock-transcribe", MockTranscriberProvider(delegate)),
        (Capability.ALIGN, "mock-align", MockAlignerProvider(delegate)),
        (Capability.EMBED, "mock-embed", MockEmbedderProvider(delegate)),
    ]
    for capability, name, adapter in adapters:
        spec = MockProvider.spec.model_copy(update={"name": name, "capabilities": [capability]})
        registry.register_instance(spec, adapter)  # type: ignore[attr-defined]
