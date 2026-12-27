"""Real FFmpeg audio application and loudness sanity checks."""

from __future__ import annotations

import re
import wave
from pathlib import Path

from toonforge.audio_fx.compiler import compile_chain, compile_visual_chain
from toonforge.core.ffmpeg import run_ffmpeg
from toonforge.core.models import EffectChain, VisualEffectChain


def apply_chain(
    input_path: str | Path, chain: EffectChain, output_path: str | Path, *, sample_rate: int = 44100
) -> Path:
    """Apply a chain to a real audio file using FFmpeg, with a safety limiter."""
    source = Path(input_path)
    destination = Path(output_path)
    if not source.exists():
        raise FileNotFoundError(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    graph = compile_chain(chain, sample_rate=sample_rate)
    # The limiter is an output safety boundary, not a user effect.  Use 0.90
    # headroom because FFmpeg's attack can overshoot its nominal limit briefly;
    # disabling auto-level prevents full-scale samples after hot input chains.
    safe_graph = (
        f"{graph},alimiter=limit=0.90:level=false" if graph else "alimiter=limit=0.90:level=false"
    )
    run_ffmpeg(
        [
            "-y",
            "-i",
            str(source),
            "-af",
            safe_graph,
            "-ar",
            str(sample_rate),
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(destination),
        ]
    )
    if not destination.exists() or destination.stat().st_size == 0:
        raise RuntimeError("FFmpeg did not produce an output audio file")
    return destination


def apply_visual_chain(
    input_path: str | Path, chain: VisualEffectChain, output_path: str | Path
) -> Path:
    """Apply a validated visual chain to a real video with FFmpeg."""
    source = Path(input_path)
    destination = Path(output_path)
    if not source.exists():
        raise FileNotFoundError(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    graph = compile_visual_chain(chain)
    arguments = ["-y", "-i", str(source)]
    if graph:
        arguments.extend(["-vf", graph])
    arguments.extend(["-an", "-c:v", "mpeg4", "-pix_fmt", "yuv420p", str(destination)])
    run_ffmpeg(arguments)
    if not destination.exists() or destination.stat().st_size == 0:
        raise RuntimeError("FFmpeg did not produce an output video file")
    return destination


def wav_duration(path: str | Path) -> float:
    "Perform the wav duration operation."
    with wave.open(str(path), "rb") as audio:
        return audio.getnframes() / audio.getframerate()


def measure_loudness(path: str | Path) -> dict[str, float]:
    """Measure integrated loudness with FFmpeg's ebur128 filter."""
    result = run_ffmpeg(
        ["-hide_banner", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"]
    )
    text = result.stderr
    integrated = re.findall(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", text)
    peaks = re.findall(r"Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS", text)
    return {
        "integrated_lufs": float(integrated[-1]) if integrated else 0.0,
        "true_peak_dbfs": float(peaks[-1]) if peaks else 0.0,
    }
