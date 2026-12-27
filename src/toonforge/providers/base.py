"""Abstract capability interfaces implemented by every provider."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from toonforge.core.models import (
    AlignmentSegment,
    DialogueLine,
    ResolvedContext,
    TranscriptSegment,
    VoiceDesign,
    VoiceProfile,
)


class TextGenerator(ABC):
    """Generate a JSON-compatible value conforming to a JSON Schema."""

    @abstractmethod
    def generate_text(
        self,
        prompt: str,
        schema: Mapping[str, Any],
        *,
        context: ResolvedContext | None = None,
        seed: int | None = None,
    ) -> dict[str, Any]:
        """Return structured output; implementations must validate untrusted output."""


class SpeechSynthesizer(ABC):
    """Synthesize text to an audio file using a saved voice profile."""

    @abstractmethod
    def synthesize(self, text: str, voice: VoiceProfile, output_path: Path) -> Path:
        """Write audio to output_path and return it."""


class VoiceDesigner(ABC):
    """Turn a natural-language voice description into candidate designs."""

    @abstractmethod
    def design(
        self,
        prompt: str,
        *,
        languages: Sequence[str] = ("en",),
        count: int = 3,
        output_dir: Path | None = None,
    ) -> list[VoiceDesign]:
        """Return at most count deterministic candidate designs."""


class VoiceCatalog(ABC):
    """List provider voices and their metadata."""

    @abstractmethod
    def list_voices(self) -> list[VoiceDesign]:
        """Return available voice metadata."""


class ImageGenerator(ABC):
    """Generate images from text with optional reference images."""

    @abstractmethod
    def generate(
        self,
        prompt: str,
        output_path: Path,
        *,
        seed: int | None = None,
        reference_images: Sequence[Path] = (),
        size: tuple[int, int] = (512, 512),
    ) -> Path:
        """Write a PNG image and return its path."""


class VideoGenerator(ABC):
    """Generate a short video from text or an image reference."""

    @abstractmethod
    def generate(
        self, prompt: str, output_path: Path, *, seed: int | None = None, duration: float = 2.0
    ) -> Path:
        """Write an MP4 video and return its path."""


class MusicGenerator(ABC):
    """Generate a music audio file."""

    @abstractmethod
    def generate(
        self, prompt: str, output_path: Path, *, duration: float = 10.0, seed: int | None = None
    ) -> Path:
        """Write audio and return its path."""


class SoundEffectGenerator(ABC):
    """Generate a sound-effect audio file."""

    @abstractmethod
    def generate(
        self, prompt: str, output_path: Path, *, duration: float = 2.0, seed: int | None = None
    ) -> Path:
        """Write audio and return its path."""


class Transcriber(ABC):
    """Transcribe audio into timed segments."""

    @abstractmethod
    def transcribe(self, audio_path: Path) -> list[TranscriptSegment]:
        """Return transcript segments."""


class Aligner(ABC):
    """Align dialogue lines to audio timing."""

    @abstractmethod
    def align(self, audio_path: Path, lines: Sequence[DialogueLine]) -> list[AlignmentSegment]:
        """Return aligned dialogue segments."""


class Embedder(ABC):
    """Embed texts into numeric vectors."""

    @abstractmethod
    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one vector per input text."""
