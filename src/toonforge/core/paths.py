"""Path safety helpers shared by storage and accounts."""

from __future__ import annotations

from pathlib import Path, PurePath, PureWindowsPath

from toonforge.core.errors import ValidationError


def safe_relative_path(value: str | Path) -> Path:
    """Reject absolute paths, drive paths, and parent traversal."""
    raw = str(value)
    windows = PureWindowsPath(raw)
    path = PurePath(raw)
    if (
        path.is_absolute()
        or windows.is_absolute()
        or bool(windows.drive)
        or bool(windows.root)
        or "\\" in raw
        or not path.parts
        or any(part in {"", ".", ".."} for part in path.parts)
        or any(part in {"", ".", ".."} for part in raw.replace("\\", "/").split("/"))
    ):
        raise ValidationError(f"Unsafe relative path: {raw}")
    return Path(*path.parts)


def ensure_within(root: Path, candidate: Path) -> Path:
    """Resolve *candidate* and prove it remains below *root*."""
    root_resolved = root.resolve()
    candidate_resolved = candidate.resolve()
    try:
        candidate_resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise ValidationError("Path escapes its permitted root") from exc
    return candidate_resolved
