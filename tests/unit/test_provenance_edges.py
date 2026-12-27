from __future__ import annotations

from pathlib import Path

import pytest

from toonforge.core.errors import ValidationError
from toonforge.core.models import ProvenanceRecord
from toonforge.storage.provenance import AssetStore
from toonforge.storage.workspace import Workspace

USER_ID = "12345678-1234-5678-1234-567812345678"


def _store(tmp_path: Path) -> AssetStore:
    return AssetStore(Workspace(tmp_path / "workspace").ensure())


def test_asset_extension_validation_and_deterministic_replay(tmp_path: Path) -> None:
    store = _store(tmp_path)
    provenance = ProvenanceRecord(provider="mock", model="m")
    for extension in ("txt", ".", "../bad", ".bad/name", ".bad\\name"):
        with pytest.raises(ValidationError):
            store.save(USER_ID, b"abc", provenance=provenance, extension=extension)
    first = store.save(
        USER_ID, b"abc", provenance=provenance, extension=".txt", asset_id="asset_fixed"
    )
    replay = store.save(
        USER_ID, b"abc", provenance=provenance, extension=".txt", asset_id="asset_fixed"
    )
    assert replay.id == first.id
    with pytest.raises(ValidationError, match="different content"):
        store.save(
            USER_ID,
            b"different",
            provenance=provenance,
            extension=".txt",
            asset_id="asset_fixed",
        )
    with pytest.raises(ValidationError):
        store.save(
            USER_ID,
            b"abc",
            provenance=provenance,
            extension=".txt",
            asset_id="bad/id",
        )


def test_asset_checksum_tamper_is_rejected(tmp_path: Path) -> None:
    store = _store(tmp_path)
    asset = store.save(
        USER_ID,
        b"abc",
        provenance=ProvenanceRecord(provider="mock", model="m"),
        extension=".txt",
    )
    path = store.workspace.root / asset.path
    path.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="checksum mismatch"):
        store.load(asset)
