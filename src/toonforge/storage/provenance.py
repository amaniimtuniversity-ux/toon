"""Asset persistence and license/provenance sidecars."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

from toonforge.core.errors import ValidationError
from toonforge.core.ids import new_id
from toonforge.core.models import Asset, LicenseRecord, ProvenanceRecord
from toonforge.core.paths import ensure_within, safe_relative_path
from toonforge.storage.atomic import atomic_write_bytes, atomic_write_json
from toonforge.storage.workspace import Workspace


class AssetStore:
    """Save assets with immutable hashes and provenance records."""

    def __init__(self, workspace: Workspace) -> None:
        self.workspace = workspace

    def save(
        self,
        user_id: str,
        data: bytes,
        *,
        series_id: str | None = None,
        kind: str = "image",
        media_type: str = "application/octet-stream",
        provenance: ProvenanceRecord,
        license_record: LicenseRecord | None = None,
        extension: str = ".bin",
        name: str = "",
        library: Literal["sfx", "music"] | None = None,
        asset_id: str | None = None,
    ) -> Asset:
        "Perform the save operation."
        if (
            len(extension) < 2
            or not extension.startswith(".")
            or any(char in extension for char in "/\\\x00")
            or ".." in extension
        ):
            raise ValidationError("Asset extension must be a simple suffix such as .png")
        digest = hashlib.sha256(data).hexdigest()
        if asset_id is not None:
            self.workspace._validate_id(asset_id, "asset")
        else:
            asset_id = new_id("asset")
        asset_root = self.workspace.ensure_user_dir(user_id) / "library" / "assets"
        if asset_id is not None:
            for candidate in asset_root.glob(f"*/*.{asset_id}.json"):
                existing = Asset.model_validate(json.loads(candidate.read_text(encoding="utf-8")))
                if (
                    existing.user_id == user_id
                    and existing.sha256 == digest
                    and Path(existing.path).suffix == extension
                    and existing.provenance == provenance
                    and existing.license == (license_record or provenance.license)
                ):
                    return existing
                raise ValidationError(
                    "Asset ID already exists with different content or provenance"
                )
        directory = asset_root / digest[:2]
        path = directory / f"{digest}{extension}"
        sidecar = path.with_name(f"{path.name}.{asset_id}.json")
        atomic_write_bytes(path, data)
        record = Asset(
            id=asset_id,
            user_id=user_id,
            series_id=series_id,
            kind=kind,
            name=name,
            library=library,
            path=str(path.relative_to(self.workspace.root)),
            sha256=digest,
            media_type=media_type,
            provenance=provenance,
            license=license_record or provenance.license,
        )
        # Identical bytes can represent different assets with different licenses.
        # Keep metadata asset-specific even when the blob is content-addressed.
        atomic_write_json(sidecar, record.model_dump(mode="json"))
        return record

    def load(self, asset: Asset) -> bytes:
        "Perform the load operation."
        relative = safe_relative_path(asset.path)
        path = ensure_within(self.workspace.root, self.workspace.root / relative)
        user_root = self.workspace.user_dir(asset.user_id).resolve()
        try:
            path.relative_to(user_root)
        except ValueError as exc:
            raise ValidationError("Asset path escapes the owning user directory") from exc
        # Asset paths were created by us; still verify the digest on reads.
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != asset.sha256:
            raise ValueError("Asset checksum mismatch")
        return data
