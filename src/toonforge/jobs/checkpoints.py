"""Atomic stage and item checkpoint storage."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from toonforge.storage.atomic import atomic_write_json
from toonforge.storage.workspace import Workspace


class CheckpointStore:
    """Keep checkpoints beside an episode so a moved workspace resumes cleanly."""

    def __init__(self, workspace: Workspace, user_id: str, series_id: str, episode_id: str) -> None:
        self.root = workspace.episode_dir(user_id, series_id, episode_id) / "checkpoints"

    def _path(self, stage: str, item: str | None = None) -> Path:
        if not stage or any(c in stage for c in "/\\"):
            raise ValueError("Invalid stage name")
        if item is None:
            return self.root / f"{stage}.json"
        if not item or any(c in item for c in "/\\"):
            raise ValueError("Invalid item ID")
        return self.root / "items" / stage / f"{item}.json"

    def save_stage(self, stage: str, value: dict[str, Any]) -> None:
        "Persist the stage operation."
        atomic_write_json(self._path(stage), value)

    def load_stage(self, stage: str) -> dict[str, Any] | None:
        "Return stage."
        path = self._path(stage)
        if not path.exists():
            return None
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None
        return value if isinstance(value, dict) else None

    def save_item(self, stage: str, item: str, value: dict[str, Any]) -> None:
        "Persist the item operation."
        atomic_write_json(self._path(stage, item), value)

    def item_exists(self, stage: str, item: str) -> bool:
        "Perform the item exists operation."
        return self._path(stage, item).exists()

    def load_item(self, stage: str, item: str) -> dict[str, Any] | None:
        "Return item."
        path = self._path(stage, item)
        if not path.exists():
            return None
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
