"""Relocatable workspace layout and traversal-proof path resolution."""

from __future__ import annotations

import uuid
from pathlib import Path

from toonforge.core.errors import ValidationError
from toonforge.core.paths import ensure_within, safe_relative_path


class Workspace:
    """Own all ToonForge files below one relocatable root."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()

    def ensure(self) -> Workspace:
        "Perform the ensure operation."
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "accounts").mkdir(exist_ok=True)
        (self.root / "users").mkdir(exist_ok=True)
        return self

    def user_dir(self, user_id: str) -> Path:
        """Return a user directory only for a valid UUID (never a username)."""
        try:
            parsed = uuid.UUID(user_id)
        except (ValueError, AttributeError) as exc:
            raise ValidationError("Invalid user UUID") from exc
        if str(parsed) != user_id.lower():
            raise ValidationError("Invalid user UUID")
        return self.root / "users" / str(parsed)

    def ensure_user_dir(self, user_id: str) -> Path:
        "Perform the ensure user dir operation."
        path = self.user_dir(user_id)
        for name in ("series", "library", "cache", "episodes"):
            (path / name).mkdir(parents=True, exist_ok=True)
        return path

    def resolve_user_path(self, user_id: str, relative: str | Path) -> Path:
        """Resolve a user file while rejecting traversal and symlink escapes."""
        root = self.ensure_user_dir(user_id)
        safe = safe_relative_path(relative)
        candidate = root / safe
        return ensure_within(root, candidate)

    def series_dir(self, user_id: str, series_id: str) -> Path:
        "Perform the series dir operation."
        self._validate_id(series_id, "series")
        return self.ensure_user_dir(user_id) / "series" / series_id

    def ensure_series_dir(self, user_id: str, series_id: str) -> Path:
        "Perform the ensure series dir operation."
        path = self.series_dir(user_id, series_id)
        for name in (
            "bible",
            "characters",
            "voices",
            "effects",
            "sfx",
            "music",
            "continuity",
        ):
            (path / name).mkdir(parents=True, exist_ok=True)
        return path

    def episode_dir(self, user_id: str, series_id: str, episode_id: str) -> Path:
        "Perform the episode dir operation."
        self._validate_id(episode_id, "episode")
        base = self.ensure_series_dir(user_id, series_id) / "episodes" / episode_id
        for name in (
            "script",
            "storyboard",
            "assets",
            "audio",
            "shots",
            "render",
            "cache",
            "logs",
            "provenance",
            "checkpoints",
        ):
            (base / name).mkdir(parents=True, exist_ok=True)
        return base

    @staticmethod
    def _validate_id(value: str, label: str) -> None:
        if not value or value in {".", ".."} or any(c in value for c in "/\\\x00"):
            raise ValidationError(f"Invalid {label} ID")
        if not all(c.isalnum() or c in "_-" for c in value):
            raise ValidationError(f"Invalid {label} ID")

    def accounts_db(self) -> Path:
        "Perform the accounts db operation."
        return self.root / "accounts" / "accounts.sqlite3"

    def master_key_path(self) -> Path:
        "Perform the master key path operation."
        return self.root / "accounts" / "master.key"

    def session_path(self) -> Path:
        "Perform the session path operation."
        return self.root / ".session"
