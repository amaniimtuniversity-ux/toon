"""Persistent, idempotent, cancellable DAG job execution."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from toonforge.core.errors import JobError, NotFoundError, ValidationError
from toonforge.core.events import EventBus
from toonforge.core.ids import new_id
from toonforge.core.models import Job, StageResult
from toonforge.jobs.checkpoints import CheckpointStore
from toonforge.jobs.context import StageContext
from toonforge.jobs.control import JobCancelled, JobTimeBudgetExceeded
from toonforge.jobs.pipeline import Pipeline, Stage
from toonforge.library.repository import LibraryRepository
from toonforge.providers.registry import ProviderRegistry
from toonforge.storage.atomic import atomic_write_json
from toonforge.storage.cache import ContentAddressedCache, cache_key, stable_hash
from toonforge.storage.workspace import Workspace

COLAB_TIME_BUDGET_SECONDS = 12 * 3600
KAGGLE_TIME_BUDGET_SECONDS = 11 * 3600 + 30 * 60


def utcnow() -> datetime:
    "Perform the utcnow operation."
    return datetime.now(timezone.utc)


class JobEngine:
    """Execute pipelines with atomic checkpoints after stages and items."""

    def __init__(
        self,
        workspace: Workspace,
        repository: LibraryRepository,
        registry: ProviderRegistry,
        *,
        events: EventBus | None = None,
        max_retries: int = 0,
        default_time_budget_seconds: int | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self.workspace = workspace
        self.repository = repository
        self.registry = registry
        self.events = events or EventBus()
        self.cache = ContentAddressedCache(workspace)
        self.max_retries = max_retries
        self.environ = os.environ if environ is None else environ
        self.default_time_budget_seconds: int | None
        if default_time_budget_seconds is not None:
            self.default_time_budget_seconds = default_time_budget_seconds
        elif self.environ.get("KAGGLE_KERNEL_RUN_TYPE"):
            self.default_time_budget_seconds = KAGGLE_TIME_BUDGET_SECONDS
        elif self.environ.get("COLAB_RELEASE_TAG") or self.environ.get("COLAB_GPU"):
            self.default_time_budget_seconds = COLAB_TIME_BUDGET_SECONDS
        else:
            self.default_time_budget_seconds = None
        self.pipelines: dict[str, Pipeline] = {}

    def register_pipeline(self, pipeline: Pipeline) -> None:
        "Perform the register pipeline operation."
        self.pipelines[pipeline.name] = pipeline

    def _job_path(self, job: Job) -> Path:
        return (
            self.workspace.episode_dir(job.user_id, job.series_id, job.episode_id)
            / "logs"
            / "job.json"
        )

    def _save_job(self, job: Job) -> None:
        job.updated_at = utcnow()
        atomic_write_json(self._job_path(job), job.model_dump(mode="json"))

    def load_job(self, user_id: str, series_id: str, episode_id: str) -> Job:
        "Return job."
        path = self.workspace.episode_dir(user_id, series_id, episode_id) / "logs" / "job.json"
        if not path.exists():
            raise JobError("Job not found; create an episode job first")
        return Job.model_validate(json.loads(path.read_text(encoding="utf-8")))

    def create_job(
        self,
        episode_id: str,
        user_id: str,
        series_id: str,
        inputs: dict[str, Any] | None = None,
        pipeline: str = "mock-episode-v1",
        time_budget_seconds: int | None = None,
    ) -> Job:
        "Persist the job operation."
        if pipeline not in self.pipelines:
            raise ValidationError(f"Unknown pipeline: {pipeline}")
        job = Job(
            id=new_id("job"),
            user_id=user_id,
            series_id=series_id,
            episode_id=episode_id,
            pipeline=pipeline,
            inputs=inputs or {},
            time_budget_seconds=(
                time_budget_seconds
                if time_budget_seconds is not None
                else self.default_time_budget_seconds
            ),
        )
        self._save_job(job)
        return job

    def request_cancel(self, user_id: str, series_id: str, episode_id: str) -> None:
        "Perform the request cancel operation."
        job = self.load_job(user_id, series_id, episode_id)
        job.cancellation_requested = True
        self._save_job(job)

    def cache_key_for(
        self,
        stage: Stage,
        pipeline_name: str,
        job: Job,
        outputs: dict[str, Any] | None = None,
    ) -> str:
        """Build a key from stage inputs, provider, model version, and parameters."""
        provider = stage.provider or pipeline_name
        model_version = stage.model_version
        if not model_version:
            try:
                model_version = self.registry.spec(provider).version
            except NotFoundError:
                model_version = "1"
        source_outputs = job.outputs if outputs is None else outputs
        input_values = {key: source_outputs[key] for key in stage.inputs if key in source_outputs}
        if not input_values and stage.inputs:
            input_values = {key: job.inputs[key] for key in stage.inputs if key in job.inputs}
        parameters = {"stage": dict(stage.parameters), "job_inputs": job.inputs}
        return cache_key(stage.name, input_values, provider, model_version, parameters)

    @staticmethod
    def _raise_control(reason: str | None) -> None:
        if reason == "cancelled":
            raise JobCancelled("Cancellation requested")
        if reason == "paused":
            raise JobTimeBudgetExceeded("Job time budget elapsed")

    def _control_stop(
        self,
        job: Job,
        status: str,
        stage: Stage | None,
        message: str,
    ) -> Job:
        persistent = self.load_job(job.user_id, job.series_id, job.episode_id)
        job.cancellation_requested = persistent.cancellation_requested or status == "cancelled"
        job.status = status  # type: ignore[assignment]
        job.current_stage = stage.name if stage else job.current_stage
        job.finished_at = utcnow() if status == "cancelled" else None
        self._save_job(job)
        if stage is not None:
            stage_result = StageResult(
                job_id=job.id,
                stage=stage.name,
                status="cancelled" if status == "cancelled" else "skipped",
                error=message,
                started_at=job.started_at,
                finished_at=utcnow(),
            )
            atomic_write_json(
                self.workspace.episode_dir(job.user_id, job.series_id, job.episode_id)
                / "logs"
                / f"stage-{stage.name}.json",
                stage_result.model_dump(mode="json"),
            )
        self.events.publish(
            "job.cancelled" if status == "cancelled" else "job.paused",
            {"job_id": job.id, "stage": stage.name if stage else None, "error": message},
        )
        return job

    def _sleep_with_control(self, seconds: float, control_check: Any) -> None:
        """Sleep in small intervals so cancellation is responsive during retries."""
        remaining = seconds
        while remaining > 0:
            self._raise_control(control_check())
            interval = min(0.05, remaining)
            time.sleep(interval)
            remaining -= interval

    def run(
        self,
        user_id: str,
        series_id: str,
        episode_id: str,
        *,
        until: str | None = None,
        resume: bool = True,
        use_latest: bool = False,
    ) -> Job:
        "Perform the run operation."
        job = self.load_job(user_id, series_id, episode_id)
        try:
            episode = self.repository.get_episode(user_id, series_id, episode_id)
        except NotFoundError:
            episode = None
        if episode is not None:
            if use_latest:
                from toonforge.library.resolver import EntityResolver

                resolved = EntityResolver(self.repository).resolve(
                    user_id, episode.series_id, episode.prompt
                )
                if resolved.context is None:
                    raise ValidationError(resolved.message or "Clarification required")
                resolved_context = resolved.context
                episode = episode.model_copy(
                    update={
                        "resolved_context": resolved_context,
                        "entity_versions": resolved_context.pinned_versions,
                        "status": "draft",
                        "completed_at": None,
                        "updated_at": utcnow(),
                    }
                )
                self.repository.save_episode(episode)
                job.inputs["resolved_context"] = resolved_context.model_dump(mode="json")
                job.inputs["context_hash"] = stable_hash(resolved_context.model_dump(mode="json"))
            elif episode.resolved_context is not None:
                frozen = episode.resolved_context.model_dump(mode="json")
                if job.inputs.get("resolved_context") != frozen:
                    job.inputs["resolved_context"] = frozen
        if job.pipeline not in self.pipelines:
            raise JobError(f"Pipeline is not registered: {job.pipeline}")
        pipeline = self.pipelines[job.pipeline]
        stages = pipeline.through(until) if until else pipeline.ordered()
        checkpoints = CheckpointStore(self.workspace, user_id, series_id, episode_id)
        state_path = checkpoints.root / "state.json"
        state: dict[str, Any] = {}
        if resume and state_path.exists():
            try:
                loaded_state = json.loads(state_path.read_text(encoding="utf-8"))
                if isinstance(loaded_state, dict):
                    state = loaded_state
            except json.JSONDecodeError:
                state = {}
        completed = state.get("completed", {})
        outputs = state.get("outputs", {})
        if not isinstance(completed, dict) or not isinstance(outputs, dict):
            completed, outputs = {}, {}
        job.status = "running"
        job.started_at = job.started_at or utcnow()
        job.outputs.update(outputs)
        self._save_job(job)

        def control_reason() -> str | None:
            "Perform the control reason operation."
            persistent = self.load_job(user_id, series_id, episode_id)
            if persistent.cancellation_requested:
                return "cancelled"
            current_deadline = (
                persistent.started_at + timedelta(seconds=persistent.time_budget_seconds)
                if persistent.started_at is not None and persistent.time_budget_seconds is not None
                else None
            )
            if current_deadline is not None and utcnow() >= current_deadline:
                return "paused"
            return None

        for stage_index, stage in enumerate(stages):
            reason = control_reason()
            if reason:
                status = "cancelled" if reason == "cancelled" else "paused"
                return self._control_stop(job, status, stage, reason)
            input_values = {key: outputs[key] for key in stage.inputs if key in outputs}
            if not input_values and stage.inputs:
                input_values = {key: job.inputs[key] for key in stage.inputs if key in job.inputs}
            key = self.cache_key_for(stage, pipeline.name, job, outputs)
            previous = completed.get(stage.name)
            if resume and isinstance(previous, dict) and previous.get("input_hash") == key:
                restored = previous.get("outputs", {})
                if isinstance(restored, dict):
                    outputs.update(restored)
                    job.outputs.update(restored)
                job.current_stage = stage.name
                self._save_job(job)
                self.events.publish(
                    "job.stage_skipped",
                    {
                        "job_id": job.id,
                        "stage": stage.name,
                        "stage_index": stage_index,
                        "stage_count": len(stages),
                    },
                )
                continue
            job.current_stage = stage.name
            self._save_job(job)
            started_at = utcnow()
            elapsed = max(0.0, (started_at - (job.started_at or started_at)).total_seconds())
            completed_count = len(completed)
            eta_seconds = (
                round(elapsed / completed_count * (len(stages) - completed_count), 3)
                if completed_count and elapsed > 0
                else None
            )
            self.events.publish(
                "job.stage_started",
                {
                    "job_id": job.id,
                    "stage": stage.name,
                    "stage_index": stage_index,
                    "stage_count": len(stages),
                    "percent": round(stage_index / max(1, len(stages)) * 100, 1),
                    "eta_seconds": eta_seconds,
                },
            )
            context = StageContext(
                job=job,
                workspace=self.workspace,
                repository=self.repository,
                registry=self.registry,
                events=self.events,
                checkpoints=checkpoints,
                cache=self.cache,
                state={"outputs": outputs, "job_inputs": job.inputs},
                control_check=control_reason,
                stage_index=stage_index,
                stage_count=len(stages),
                stage_started_at=started_at,
            )
            last_error: Exception | None = None
            for attempt in range(self.max_retries + 1):
                try:
                    self._raise_control(control_reason())
                    result = stage.handler(context)
                    self._raise_control(control_reason())
                    missing = set(stage.outputs) - set(result)
                    if missing:
                        raise ValidationError(
                            f"Stage {stage.name} did not declare outputs: {sorted(missing)}"
                        )
                    outputs.update(result)
                    output_hash = stable_hash(result)
                    self.cache.put(json.dumps(result, sort_keys=True, default=str).encode(), key)
                    record = {
                        "input_hash": key,
                        "output_hash": output_hash,
                        "outputs": result,
                        "finished_at": utcnow().isoformat(),
                    }
                    checkpoints.save_stage(stage.name, record)
                    completed[stage.name] = record
                    state = {"completed": completed, "outputs": outputs}
                    atomic_write_json(state_path, state)
                    stage_result = StageResult(
                        job_id=job.id,
                        stage=stage.name,
                        status="succeeded",
                        input_hash=key,
                        output_hash=output_hash,
                        started_at=started_at,
                        finished_at=utcnow(),
                    )
                    atomic_write_json(
                        self.workspace.episode_dir(user_id, series_id, episode_id)
                        / "logs"
                        / f"stage-{stage.name}.json",
                        stage_result.model_dump(mode="json"),
                    )
                    job.outputs.update(result)
                    self._save_job(job)
                    self.events.publish(
                        "job.stage_succeeded",
                        {
                            "job_id": job.id,
                            "stage": stage.name,
                            "stage_index": stage_index,
                            "stage_count": len(stages),
                            "percent": round((stage_index + 1) / max(1, len(stages)) * 100, 1),
                            "eta_seconds": eta_seconds,
                        },
                    )
                    last_error = None
                    break
                except (JobCancelled, JobTimeBudgetExceeded) as exc:
                    status = "cancelled" if isinstance(exc, JobCancelled) else "paused"
                    return self._control_stop(job, status, stage, str(exc))
                except Exception as exc:
                    last_error = exc
                    if attempt < self.max_retries:
                        self._sleep_with_control(min(30, 0.25 * (2**attempt)), control_reason)
                        continue
                    job.status = "failed"
                    job.finished_at = utcnow()
                    failure = StageResult(
                        job_id=job.id,
                        stage=stage.name,
                        status="failed",
                        error=str(exc),
                        started_at=started_at,
                        finished_at=utcnow(),
                    )
                    atomic_write_json(
                        self.workspace.episode_dir(user_id, series_id, episode_id)
                        / "logs"
                        / f"stage-{stage.name}.json",
                        failure.model_dump(mode="json"),
                    )
                    self._save_job(job)
                    self.events.publish(
                        "job.stage_failed",
                        {"job_id": job.id, "stage": stage.name, "error": str(exc)},
                    )
                    return job
            if last_error:
                return job
        job.current_stage = stages[-1].name if stages else None
        final_stage = pipeline.ordered()[-1].name if pipeline.ordered() else None
        job.status = "completed" if until is None or until == final_stage else "paused"
        job.finished_at = utcnow() if job.status == "completed" else None
        self._save_job(job)
        self.events.publish(
            "job.completed" if job.status == "completed" else "job.paused", {"job_id": job.id}
        )
        return job
