"""Cooperative job-control signals shared by the engine and stage contexts."""

from __future__ import annotations

from toonforge.core.errors import JobError


class JobCancelled(JobError):
    """Raised inside a stage when persistent cancellation is requested."""


class JobTimeBudgetExceeded(JobError):
    """Raised inside a stage when its durable time budget has elapsed."""
