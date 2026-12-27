from __future__ import annotations

import os
import uuid
from pathlib import Path, PureWindowsPath

import pytest

from toonforge.core.errors import ValidationError
from toonforge.core.paths import ensure_within, safe_relative_path
from toonforge.storage.atomic import atomic_write_bytes
from toonforge.storage.workspace import Workspace


@pytest.mark.parametrize(
    "value",
    [
        "",
        ".",
        "..",
        "C:/escape",
        "C:\\escape",
        "\\\\server\\share\\escape",
        "\\\\?\\C:\\escape",
        "folder/../escape",
        "folder//escape",
        "folder/./escape",
        "folder\\escape",
    ],
)
def test_windows_and_posix_traversal_forms_are_rejected(value: str) -> None:
    with pytest.raises(ValidationError):
        safe_relative_path(value)


def test_windows_drive_and_long_unicode_relative_paths() -> None:
    windows = PureWindowsPath("C:\\toonforge\\asset.wav")
    assert windows.drive
    with pytest.raises(ValidationError):
        safe_relative_path(str(windows))
    value = "चिंटू/" + ("é" * 80) + "/" + ("x" * 180)
    parsed = safe_relative_path(value)
    assert parsed.parts[0] == "चिंटू"
    assert len(str(parsed)) > 260


def test_ensure_within_rejects_sibling_and_symlink_escape(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    safe = root / "safe.txt"
    assert ensure_within(root, safe) == safe.resolve()
    with pytest.raises(ValidationError, match="escapes"):
        ensure_within(root, tmp_path / "outside.txt")
    external = tmp_path / "external.txt"
    external.write_text("outside", encoding="utf-8")
    try:
        (root / "link.txt").symlink_to(external)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are unavailable")
    with pytest.raises(ValidationError, match="escapes"):
        ensure_within(root, root / "link.txt")


def test_hindi_entity_names_remain_persistent(series_env, repository) -> None:
    user, series = series_env
    name = "चिंटू" * 16
    character = repository.add_character(user.id, series.id, name, aliases=["चिंटू"])
    assert repository.get_character(user.id, series.id, character.id).name == name


@pytest.mark.skipif(
    os.name == "nt", reason="long-path filesystem integration requires a long-path-enabled host"
)
def test_real_long_unicode_asset_path_roundtrip(tmp_path: Path) -> None:
    workspace = Workspace(tmp_path / "workspace").ensure()
    user_id = str(uuid.uuid4())
    relative = Path(*(f"{index}-" + "चिंटू" * 8 for index in range(12))) / "asset.bin"
    assert len(str(relative)) > 260
    destination = workspace.resolve_user_path(user_id, relative)
    atomic_write_bytes(destination, b"long-path-content")
    assert destination.read_bytes() == b"long-path-content"
    assert destination.resolve().is_relative_to(workspace.user_dir(user_id).resolve())
