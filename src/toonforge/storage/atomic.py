"""Atomic filesystem writes used by every persistent repository."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    temp_path = Path(temporary)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
        try:
            directory_fd = os.open(str(path.parent), os.O_DIRECTORY)
        except (AttributeError, OSError):
            directory_fd = None
        if directory_fd is not None:
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write bytes atomically, leaving the old file intact on failure."""
    _atomic_write(path, data)


def atomic_write_text(path: Path, text: str) -> None:
    """Write UTF-8 text atomically."""
    _atomic_write(path, text.encode("utf-8"))


def atomic_write_json(path: Path, value: Any) -> None:
    """Write deterministic, UTF-8 JSON atomically."""
    text = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, default=str)
    _atomic_write(path, (text + "\n").encode("utf-8"))
