from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from toonforge.core.errors import ValidationError
from toonforge.core.models import ProvenanceRecord
from toonforge.licensing.policy import PolicyEngine, normalize_license
from toonforge.storage.atomic import atomic_write_json, atomic_write_text
from toonforge.storage.cache import ContentAddressedCache, cache_key
from toonforge.storage.workspace import Workspace


def test_license_policy_modes() -> None:
    assert PolicyEngine("commercial-safe").evaluate("CC0").decision == "allow"
    assert PolicyEngine("commercial-safe").evaluate("CC BY-NC", commercial=True).decision == "block"
    assert PolicyEngine("commercial-safe").evaluate("unknown", commercial=True).decision == "block"
    assert PolicyEngine("personal").evaluate("CC BY-NC", commercial=False).decision == "warn"
    assert PolicyEngine("permissive-research").evaluate("OpenRAIL-M").decision == "warn"
    assert normalize_license("apache-2.0").commercial_ok


def test_atomic_writes_cache_and_paths(tmp_path: Path) -> None:
    workspace = Workspace(tmp_path / "ws").ensure()
    path = tmp_path / "ws" / "nested" / "value.json"
    atomic_write_json(path, {"hello": "world"})
    assert path.exists()
    atomic_write_text(path.with_suffix(".txt"), "ok")
    assert path.with_suffix(".txt").read_text() == "ok"
    with pytest.raises(ValidationError):
        workspace.resolve_user_path("not-a-uuid", "x")
    cache = ContentAddressedCache(workspace)
    digest = cache.put(b"abc", "key")
    assert hashlib.sha256(b"abc").hexdigest() == digest
    assert cache.get("key") == b"abc"
    assert cache.stats()["objects"] == 1
    assert cache.clear() == 1
    assert cache_key("stage", {"x": 1}, "p", "v", {}) == cache_key("stage", {"x": 1}, "p", "v", {})
    assert cache_key("stage", {"x": 1}, "p", "v", {}) != cache_key("stage", {"x": 2}, "p", "v", {})


def test_asset_provenance(tmp_path: Path) -> None:
    from toonforge.storage.provenance import AssetStore

    workspace = Workspace(tmp_path / "ws").ensure()
    user_id = "12345678-1234-5678-1234-567812345678"
    provenance = ProvenanceRecord(provider="mock", model="m")
    asset = AssetStore(workspace).save(user_id, b"abc", provenance=provenance, extension=".txt")
    assert AssetStore(workspace).load(asset) == b"abc"
    assert asset.provenance.provider == "mock"
