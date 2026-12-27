"""Portable, checksummed Series Memory bundles with zip-slip protection."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from toonforge.core.errors import AlreadyExistsError, BundleError, NotFoundError, ToonForgeError
from toonforge.core.models import Asset, Series
from toonforge.library.repository import LibraryRepository
from toonforge.storage.atomic import atomic_write_bytes, atomic_write_json
from toonforge.storage.bundle import BundleReader, BundleWriter
from toonforge.storage.provenance import AssetStore


class SeriesBundleService:
    """Export and import a whole series without executing bundle content."""

    def __init__(self, repository: LibraryRepository) -> None:
        self.repository = repository
        self.workspace = repository.workspace

    def export(self, user_id: str, series_reference: str, destination: Path) -> Path:
        "Perform the export operation."
        series = self.repository.get_series(user_id, series_reference)
        payload = self.repository.export_snapshot(user_id, series.id)
        files: dict[str, bytes] = {
            "payload.json": json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        }
        asset_paths: dict[str, str] = {}
        for asset_data in payload.get("assets", []):
            asset = Asset.model_validate(asset_data)
            try:
                data = AssetStore(self.workspace).load(asset)
            except (OSError, ValueError, ToonForgeError) as exc:
                raise BundleError(f"Asset cannot be exported: {asset.id}") from exc
            suffix = Path(asset.path).suffix
            name = f"assets/{asset.sha256}{suffix}"
            files[name] = data
            asset_paths[asset.id] = name
        if asset_paths:
            payload["asset_paths"] = asset_paths
            files["payload.json"] = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode(
                "utf-8"
            )
        self.workspace.root.mkdir(parents=True, exist_ok=True)
        BundleWriter().write(destination, files, {"series_id": series.id, "name": series.name})
        return destination

    def import_bundle(self, user_id: str, source: Path) -> Series:
        """Validate a complete bundle before importing any series data."""
        _manifest, files = BundleReader().read(source)
        try:
            payload = json.loads(files["payload.json"].decode("utf-8"))
        except (KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BundleError("Bundle payload.json is missing or invalid") from exc
        if not isinstance(payload, dict) or payload.get("schema_version") != 1:
            raise BundleError("Unsupported payload schema")
        try:
            series = Series.model_validate(payload["series"])
            asset_values = payload.get("assets", [])
            asset_paths = payload.get("asset_paths", {})
            if not isinstance(asset_values, list) or not isinstance(asset_paths, dict):
                raise ValueError("assets and asset_paths have invalid types")
            assets = [Asset.model_validate(value) for value in asset_values]
        except (KeyError, TypeError, ValueError) as exc:
            raise BundleError(f"Invalid series or asset payload: {exc}") from exc

        # Validate all asset references and digests before writing the series.
        for asset in assets:
            if asset.series_id != series.id:
                raise BundleError(f"Asset series mismatch: {asset.id}")
            member = asset_paths.get(asset.id)
            if not isinstance(member, str) or member not in files:
                raise BundleError(f"Asset payload is missing: {asset.id}")
            if hashlib.sha256(files[member]).hexdigest() != asset.sha256:
                raise BundleError(f"Asset checksum mismatch: {asset.id}")

        # IDs are scoped by user directory. Refuse accidental overwrite rather
        # than silently merging two different series with the same ID/name.
        try:
            self.repository.get_series(user_id, series.id)
        except NotFoundError:
            pass
        else:
            raise AlreadyExistsError("Series already exists in this workspace")
        try:
            self.repository.get_series(user_id, series.name)
        except NotFoundError:
            pass
        else:
            raise AlreadyExistsError("A series with this name already exists")
        try:
            imported = self.repository.import_snapshot(user_id, payload)
        except AlreadyExistsError:
            raise
        except (ToonForgeError, KeyError, TypeError, ValueError) as exc:
            raise BundleError(f"Invalid series payload: {exc}") from exc

        for asset in assets:
            self.workspace._validate_id(asset.id, "asset")
            member = asset_paths[asset.id]
            data = files[member]
            suffix = Path(member).suffix
            relative = Path("library") / "assets" / asset.sha256[:2] / f"{asset.sha256}{suffix}"
            destination = self.workspace.resolve_user_path(user_id, relative)
            atomic_write_bytes(destination, data)
            stored = asset.model_copy(
                update={
                    "user_id": user_id,
                    "path": str(destination.relative_to(self.workspace.root)),
                }
            )
            sidecar = destination.with_name(f"{destination.name}.{stored.id}.json")
            atomic_write_json(sidecar, stored.model_dump(mode="json"))
            if stored.library in {"sfx", "music"}:
                index = (
                    self.workspace.series_dir(user_id, series.id)
                    / stored.library
                    / f"{stored.id}.json"
                )
                atomic_write_json(index, stored.model_dump(mode="json"))
        return imported
