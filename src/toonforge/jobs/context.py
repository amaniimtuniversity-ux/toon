"""Context passed to a running stage."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from toonforge.core.events import Event, EventBus
from toonforge.core.models import Job
from toonforge.core.paths import ensure_within, safe_relative_path
from toonforge.jobs.checkpoints import CheckpointStore
from toonforge.jobs.control import JobCancelled, JobTimeBudgetExceeded
from toonforge.library.repository import LibraryRepository
from toonforge.providers.registry import ProviderRegistry
from toonforge.storage.cache import ContentAddressedCache
from toonforge.storage.workspace import Workspace


@dataclass
class StageContext:
    "Public contract for StageContext."

    job: Job
    workspace: Workspace
    repository: LibraryRepository
    registry: ProviderRegistry
    events: EventBus
    checkpoints: CheckpointStore
    cache: ContentAddressedCache
    state: dict[str, Any] = field(default_factory=dict)
    control_check: Callable[[], str | None] = field(default=lambda: None, repr=False)
    stage_index: int = 0
    stage_count: int = 1
    stage_started_at: datetime | None = None

    @property
    def episode_dir(self) -> Path:
        "Perform the episode dir operation."
        return self.workspace.episode_dir(self.job.user_id, self.job.series_id, self.job.episode_id)

    def emit(self, event_type: str, data: dict[str, Any] | None = None) -> Event:
        "Perform the emit operation."
        payload = {"job_id": self.job.id, "stage": self.job.current_stage, **(data or {})}
        return self.events.publish(event_type, payload)

    def check_controls(self) -> None:
        """Raise a control signal at a cooperative stage/item boundary."""
        reason = self.control_check()
        if reason == "cancelled":
            raise JobCancelled("Cancellation requested during stage")
        if reason == "paused":
            raise JobTimeBudgetExceeded("Job time budget elapsed during stage")

    def progress(
        self, completed_items: int, total_items: int, item: str | None = None
    ) -> dict[str, Any]:
        """Publish stage/item progress with an elapsed-time-based ETA estimate."""
        self.check_controls()
        if completed_items < 0 or total_items < 0:
            raise ValueError("Progress counts cannot be negative")
        fraction = 1.0 if total_items == 0 else min(1.0, completed_items / total_items)
        overall = (self.stage_index + fraction) / max(1, self.stage_count)
        percent = round(min(100.0, overall * 100), 1)
        eta_seconds: float | None = None
        if self.stage_started_at is not None and 0 < overall < 1:
            elapsed = max(
                0.0,
                (datetime.now(timezone.utc) - self.stage_started_at).total_seconds(),
            )
            eta_seconds = round(elapsed * (1.0 - overall) / overall, 3)
        payload = {
            "stage_index": self.stage_index,
            "stage_count": self.stage_count,
            "item": item,
            "completed_items": completed_items,
            "total_items": total_items,
            "percent": percent,
            "eta_seconds": eta_seconds,
        }
        self.emit("job.progress", payload)
        return payload

    def save_item(self, stage: str, item: str, value: dict[str, Any]) -> None:
        "Persist the item operation."
        self.check_controls()
        self.checkpoints.save_item(stage, item, value)
        self.emit("job.item_checkpoint", {"stage": stage, "item": item})

    def item_complete(self, stage: str, item: str) -> bool:
        "Perform the item complete operation."
        self.check_controls()
        return self.checkpoints.item_exists(stage, item)

    def load_item(self, stage: str, item: str) -> dict[str, Any] | None:
        "Return item."
        return self.checkpoints.load_item(stage, item)

    def write_json(self, relative: str, value: dict[str, Any]) -> Path:
        """Write a JSON artifact only beneath the current episode directory."""
        self.check_controls()
        from toonforge.storage.atomic import atomic_write_json

        path = ensure_within(self.episode_dir, self.episode_dir / safe_relative_path(relative))
        atomic_write_json(path, value)
        return path
