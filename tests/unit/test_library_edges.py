from __future__ import annotations

import pytest

from toonforge.core.errors import AlreadyExistsError, NotFoundError, ValidationError
from toonforge.core.models import ContinuityEntry, Episode, ResolvedContext, SeriesBible


def test_repository_names_props_episodes_and_errors(repository, series_env) -> None:
    user, series = series_env
    assert repository.get_series(user.id, "Test Cartoon").id == series.id
    updated = series.model_copy(update={"bible": SeriesBible(title="Test Cartoon", logline="new")})
    repository.save_series(updated)
    assert repository.get_series(user.id, series.id).bible.logline == "new"
    with pytest.raises(AlreadyExistsError):
        repository.create_series(user.id, "test cartoon", SeriesBible(title="test cartoon"))
    prop = repository.add_prop(user.id, series.id, "Magic ring", aliases=["ring"])
    assert repository.list_props(user.id, series.id)[0].id == prop.id
    character = repository.add_character(user.id, series.id, "Temporary")
    repository.remove_character(user.id, series.id, character.id)
    with pytest.raises(NotFoundError):
        repository.get_character(user.id, series.id, character.id)
    context = ResolvedContext(series_id=series.id, series_name=series.name, bible=series.bible)
    episode = Episode(
        id="ep_edges",
        user_id=user.id,
        series_id=series.id,
        name="Edge",
        prompt="x",
        resolved_context=context,
    )
    repository.create_episode(episode)
    episode.status = "paused"
    repository.save_episode(episode)
    assert repository.list_episodes(user.id, series.id)[0].status == "paused"
    entry = ContinuityEntry(id="continuity_edge", series_id=series.id, summary="summary")
    repository.append_continuity(user.id, series.id, entry)
    assert repository.list_continuity(user.id, series.id)[0].summary == "summary"
    with pytest.raises(ValidationError):
        repository.update_character(user.id, series.id, "bad/id", {})
    with pytest.raises(NotFoundError):
        repository.get_episode(user.id, series.id, "missing")


def test_resolver_empty_series_and_props(repository, series_env) -> None:
    from toonforge.library.resolver import EntityResolver

    user, series = series_env
    resolver = EntityResolver(repository)
    empty = resolver.resolve(user.id, series.id, "a quiet scene")
    assert empty.status == "resolved" and empty.context.characters == []
    prop = repository.add_prop(user.id, series.id, "Magic ring", aliases=["ring"])
    result = resolver.resolve(user.id, series.id, "ring")
    assert result.context.props[0].id == prop.id
