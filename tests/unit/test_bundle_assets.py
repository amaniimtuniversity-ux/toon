from __future__ import annotations

from pathlib import Path

from toonforge.core.models import ProvenanceRecord, SeriesBible
from toonforge.library.bundle import SeriesBundleService
from toonforge.library.repository import LibraryRepository
from toonforge.storage.provenance import AssetStore
from toonforge.storage.workspace import Workspace


def test_bundle_includes_asset_and_provenance(tmp_path: Path) -> None:
    first_workspace = Workspace(tmp_path / "first").ensure()
    first_repo = LibraryRepository(first_workspace)
    from toonforge.accounts.service import AccountService

    user = AccountService(first_workspace).register("bundle-user", "abcdefghijkl1")
    series = first_repo.create_series(user.id, "Assets", SeriesBible(title="Assets"))
    asset = AssetStore(first_workspace).save(
        user.id,
        b"image bytes",
        series_id=series.id,
        provenance=ProvenanceRecord(provider="mock", model="m"),
        extension=".png",
    )
    bundle = SeriesBundleService(first_repo)
    path = bundle.export(user.id, series.id, tmp_path / "assets.toonseries")
    second_workspace = Workspace(tmp_path / "second").ensure()
    second_repo = LibraryRepository(second_workspace)
    imported = SeriesBundleService(second_repo).import_bundle(user.id, path)
    assets = second_repo.export_snapshot(user.id, imported.id)["assets"]
    assert len(assets) == 1
    assert assets[0]["sha256"] == asset.sha256
    stored = second_workspace.root / assets[0]["path"]
    assert stored.read_bytes() == b"image bytes"
