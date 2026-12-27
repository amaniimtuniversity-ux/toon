from __future__ import annotations

from pathlib import Path

from toonforge.core.models import Episode, SeriesBible
from toonforge.jobs.engine import JobEngine
from toonforge.jobs.episode import build_mock_episode_pipeline
from toonforge.library.resolver import EntityResolver
from toonforge.library.voices import VoiceService


def _make_episode(
    repository, workspace, registry, user, series, prompt: str, episode_id: str
) -> tuple[Episode, object]:
    resolved = EntityResolver(repository).resolve(user.id, series.id, prompt)
    assert resolved.context is not None
    episode = Episode(
        id=episode_id,
        user_id=user.id,
        series_id=series.id,
        name=episode_id,
        prompt=prompt,
        resolved_context=resolved.context,
        entity_versions=resolved.context.pinned_versions,
    )
    repository.create_episode(episode)
    engine = JobEngine(workspace, repository, registry)
    engine.register_pipeline(build_mock_episode_pipeline(workspace, repository, registry))
    engine.create_job(
        episode.id,
        user.id,
        series.id,
        inputs={
            "resolved_context": resolved.context.model_dump(mode="json"),
            "prompt": prompt,
            "context_hash": "test",
        },
    )
    return episode, engine


def test_full_series_memory_episode_and_reuse(
    tmp_path: Path, workspace, repository, registry, accounts
) -> None:
    user = accounts.register("integration-user", "abcdefghijkl1")
    series = repository.create_series(user.id, "Integration", SeriesBible(title="Integration"))
    first = repository.add_character(
        user.id,
        series.id,
        "Chintu",
        aliases=["चिंटू"],
        languages=["hi", "en"],
        personality_traits=["cheerful"],
    )
    second = repository.add_character(
        user.id, series.id, "Dadi", aliases=["दादी"], languages=["hi", "en"]
    )
    repository.add_location(user.id, series.id, "Park", aliases=["पार्क"])
    voices = VoiceService(repository)
    candidates = voices.suggest(
        user.id, series.id, first.id, registry.get("mock-voice-catalog").list_voices(), count=2
    )
    voices.choose(user.id, series.id, candidates[0].id)
    episode, engine = _make_episode(
        repository, workspace, registry, user, series, "चिंटू और दादी पार्क जाते हैं", "ep_one"
    )
    assert {c.id for c in episode.resolved_context.characters} == {first.id, second.id}
    assert episode.resolved_context.voices[0].character_id == first.id
    job = engine.run(user.id, series.id, episode.id)
    assert job.status == "completed"
    final = workspace.episode_dir(user.id, series.id, episode.id) / "render" / "final.mp4"
    assert final.exists() and final.stat().st_size > 100
    assert len(repository.list_continuity(user.id, series.id)) == 1
    second_episode, second_engine = _make_episode(
        repository, workspace, registry, user, series, "Chintu and Dadi", "ep_two"
    )
    assert second_episode.resolved_context.voices
    assert second_engine.run(user.id, series.id, second_episode.id).status == "completed"
    assert len(repository.list_continuity(user.id, series.id)) == 2


def test_full_episode_resumes_from_mid_run_checkpoint(
    workspace, repository, registry, accounts
) -> None:
    """Pause after storyboard, then resume the real pipeline without rerunning it."""
    user = accounts.register("resume-episode-user", "abcdefghijkl1")
    series = repository.create_series(user.id, "Resume Studio", SeriesBible(title="Resume Studio"))
    character = repository.add_character(
        user.id, series.id, "Chintu", aliases=["चिंटू"], languages=["hi", "en"]
    )
    prompt = "चिंटू goes to the park"
    resolved = EntityResolver(repository).resolve(user.id, series.id, prompt)
    assert resolved.context is not None
    episode = Episode(
        id="ep_mid_run",
        user_id=user.id,
        series_id=series.id,
        name="Mid-run resume",
        prompt=prompt,
        resolved_context=resolved.context,
        entity_versions=resolved.context.pinned_versions,
    )
    repository.create_episode(episode)
    engine = JobEngine(workspace, repository, registry)
    engine.register_pipeline(build_mock_episode_pipeline(workspace, repository, registry))
    engine.create_job(
        episode.id,
        user.id,
        series.id,
        inputs={
            "resolved_context": resolved.context.model_dump(mode="json"),
            "prompt": prompt,
            "context_hash": "mid-run-test",
        },
    )

    paused = engine.run(user.id, series.id, episode.id, until="storyboard")
    assert paused.status == "paused"
    assert paused.current_stage == "storyboard"
    episode_dir = workspace.episode_dir(user.id, series.id, episode.id)
    script_path = episode_dir / "script" / "script.json"
    storyboard_path = episode_dir / "storyboard" / "storyboard.json"
    assert script_path.exists() and storyboard_path.exists()
    script_before = script_path.read_bytes()
    storyboard_before = storyboard_path.read_bytes()
    assert (episode_dir / "checkpoints" / "state.json").exists()

    completed = engine.run(user.id, series.id, episode.id, resume=True)
    assert completed.status == "completed"
    assert completed.current_stage == "final"
    assert completed.outputs["final"]["video"] == "render/final.mp4"
    assert (episode_dir / "render" / "final.mp4").stat().st_size > 100
    assert script_path.read_bytes() == script_before
    assert storyboard_path.read_bytes() == storyboard_before
    assert repository.get_episode(user.id, series.id, episode.id).status == "completed"
    assert len(repository.list_continuity(user.id, series.id)) == 1
    assert (
        resolved.context.pinned_versions[f"character:{character.id}"] == character.current_version
    )
