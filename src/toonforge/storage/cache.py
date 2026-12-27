"""Content-addressed cache with deterministic keys."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from toonforge.storage.atomic import atomic_write_bytes
from toonforge.storage.workspace import Workspace


def stable_hash(value: Any) -> str:
    """Hash canonical JSON-compatible data."""
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def cache_key(stage: str, inputs: Any, provider: str, model_version: str, params: Any) -> str:
    """Build the specified stage/input/provider/model/parameter cache key."""
    return stable_hash(
        {
            "stage": stage,
            "inputs": inputs,
            "provider": provider,
            "model_version": model_version,
            "params": params,
        }
    )


class ContentAddressedCache:
    """Store blobs by SHA-256 and index keys in a small JSON manifest."""

    def __init__(self, workspace: Workspace) -> None:
        self.workspace = workspace
        self.root = workspace.root / "cache"
        self.root.mkdir(parents=True, exist_ok=True)

    def put(self, data: bytes, key: str | None = None) -> str:
        "Perform the put operation."
        digest = hashlib.sha256(data).hexdigest()
        destination = self.root / digest[:2] / digest
        if not destination.exists():
            atomic_write_bytes(destination, data)
        if key:
            index = self.root / "keys.json"
            values: dict[str, str] = {}
            if index.exists():
                values = json.loads(index.read_text(encoding="utf-8"))
            values[key] = digest
            from toonforge.storage.atomic import atomic_write_json

            atomic_write_json(index, values)
        return digest

    def get(self, key_or_digest: str) -> bytes | None:
        "Perform the get operation."
        index = self.root / "keys.json"
        digest = key_or_digest
        if index.exists():
            values = json.loads(index.read_text(encoding="utf-8"))
            digest = values.get(key_or_digest, key_or_digest)
        path = self.root / digest[:2] / digest
        return path.read_bytes() if path.exists() else None

    def clear(self) -> int:
        "Perform the clear operation."
        count = 0
        for path in self.root.glob("*/*"):
            if path.is_file() and path.name != "keys.json":
                path.unlink()
                count += 1
        index = self.root / "keys.json"
        if index.exists():
            index.unlink()
        return count

    def stats(self) -> dict[str, int | str]:
        "Perform the stats operation."
        files = [p for p in self.root.glob("*/*") if p.is_file() and p.name != "keys.json"]
        return {
            "objects": len(files),
            "bytes": sum(p.stat().st_size for p in files),
            "root": str(self.root),
        }
