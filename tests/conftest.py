from __future__ import annotations

from pathlib import Path

import pytest

from toonforge.accounts.service import AccountService
from toonforge.library.repository import LibraryRepository
from toonforge.providers.mock import build_mock_registry
from toonforge.providers.registry import ProviderRegistry
from toonforge.storage.workspace import Workspace


@pytest.fixture
def workspace(tmp_path: Path) -> Workspace:
    return Workspace(tmp_path / "workspace").ensure()


@pytest.fixture
def accounts(workspace: Workspace) -> AccountService:
    return AccountService(workspace)


@pytest.fixture
def repository(workspace: Workspace) -> LibraryRepository:
    return LibraryRepository(workspace)


@pytest.fixture
def registry() -> ProviderRegistry:
    result = ProviderRegistry()
    build_mock_registry(result)
    return result


@pytest.fixture
def series_env(accounts: AccountService, repository: LibraryRepository):
    user = accounts.register("alice", "abcdefghijkl1")
    from toonforge.core.models import SeriesBible

    series = repository.create_series(user.id, "Test Cartoon", SeriesBible(title="Test Cartoon"))
    return user, series
