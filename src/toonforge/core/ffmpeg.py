"""FFmpeg discovery and safe subprocess execution."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

from toonforge.core.errors import FFmpegNotFoundError


def find_ffmpeg() -> str:
    """Find system FFmpeg or the imageio-ffmpeg packaged binary."""
    configured = os.environ.get("TOONFORGE_FFMPEG")
    if configured and Path(configured).exists():
        return configured
    system = shutil.which("ffmpeg")
    if system:
        return system
    try:
        import imageio_ffmpeg  # type: ignore[import-untyped]

        return str(imageio_ffmpeg.get_ffmpeg_exe())
    except (ImportError, RuntimeError, OSError) as exc:
        raise FFmpegNotFoundError(
            "FFmpeg not found; install ffmpeg or install the imageio-ffmpeg extra"
        ) from exc


def run_ffmpeg(arguments: Sequence[str], *, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    """Run FFmpeg without a shell and include useful errors on failure."""
    executable = find_ffmpeg()
    try:
        result = subprocess.run(
            [executable, *arguments],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise FFmpegNotFoundError(f"FFmpeg timed out: {exc}") from exc
    if result.returncode != 0:
        raise FFmpegNotFoundError(f"FFmpeg failed: {result.stderr[-2000:]}")
    return result


def find_ffprobe() -> str | None:
    """Return ffprobe when installed; FFmpeg remains a documented fallback."""
    configured = os.environ.get("TOONFORGE_FFPROBE")
    if configured and Path(configured).exists():
        return configured
    return shutil.which("ffprobe")


def probe_duration(path: str | Path) -> float:
    """Return media duration using ffprobe, or FFmpeg's duration metadata."""
    source = Path(path)
    executable = find_ffprobe()
    if executable:
        try:
            result = subprocess.run(
                [
                    executable,
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    str(source),
                ],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if result.returncode == 0:
                value = float(result.stdout.strip())
                if value >= 0:
                    return value
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
    # imageio-ffmpeg ships FFmpeg but not ffprobe.  Its input metadata provides
    # the same duration acceptance signal without adding a platform dependency.
    result = run_ffmpeg(["-hide_banner", "-i", str(source), "-f", "null", "-"])
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", result.stderr)
    if not match:
        raise FFmpegNotFoundError(f"Could not determine media duration: {source}")
    hours, minutes, seconds = match.groups()
    duration = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    if duration < 0:
        raise FFmpegNotFoundError(f"Invalid media duration: {source}")
    return duration
