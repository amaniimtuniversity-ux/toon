"""Series-scoped SFX and music libraries with provenance and licensing."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Literal

from toonforge.core.errors import NotFoundError, ValidationError
from toonforge.core.models import (
    Asset,
    EffectChain,
    LicenseRecord,
    ProvenanceRecord,
    Series,
)
from toonforge.library.repository import LibraryRepository, validate_entity_name
from toonforge.storage.atomic import atomic_write_json
from toonforge.storage.provenance import AssetStore

MediaKind = Literal["sfx", "music"]


class MediaLibrary:
    """Persist SFX/music assets and their series-level index records."""

    def __init__(self, repository: LibraryRepository) -> None:
        self.repository = repository
        self.workspace = repository.workspace
        self.assets = AssetStore(self.workspace)

    def _series(self, user_id: str, series_reference: str) -> Series:
        return self.repository.get_series(user_id, series_reference)

    def _index_path(self, user_id: str, series_id: str, kind: MediaKind, asset_id: str) -> Path:
        self.workspace._validate_id(asset_id, "asset")
        return self.workspace.series_dir(user_id, series_id) / kind / f"{asset_id}.json"

    def add(
        self,
        user_id: str,
        series_reference: str,
        *,
        kind: MediaKind,
        name: str,
        data: bytes,
        provenance: ProvenanceRecord,
        license_record: LicenseRecord | None = None,
        extension: str = ".wav",
        media_type: str = "audio/wav",
    ) -> Asset:
        """Add one binary asset with immutable hash, provenance, and license."""
        if not data:
            raise ValidationError("Media asset data cannot be empty")
        validate_entity_name(name)
        series = self._series(user_id, series_reference)
        asset = self.assets.save(
            user_id,
            data,
            series_id=series.id,
            kind=kind,
            media_type=media_type,
            provenance=provenance,
            license_record=license_record,
            extension=extension,
            name=name,
            library=kind,
        )
        atomic_write_json(
            self._index_path(user_id, series.id, kind, asset.id), asset.model_dump(mode="json")
        )
        return asset

    def add_sfx(
        self,
        user_id: str,
        series_reference: str,
        name: str,
        data: bytes,
        *,
        provenance: ProvenanceRecord,
        license_record: LicenseRecord | None = None,
        extension: str = ".wav",
        media_type: str = "audio/wav",
    ) -> Asset:
        "Persist the sfx operation."
        return self.add(
            user_id,
            series_reference,
            kind="sfx",
            name=name,
            data=data,
            provenance=provenance,
            license_record=license_record,
            extension=extension,
            media_type=media_type,
        )

    def add_music(
        self,
        user_id: str,
        series_reference: str,
        name: str,
        data: bytes,
        *,
        provenance: ProvenanceRecord,
        license_record: LicenseRecord | None = None,
        extension: str = ".wav",
        media_type: str = "audio/wav",
    ) -> Asset:
        "Persist the music operation."
        return self.add(
            user_id,
            series_reference,
            kind="music",
            name=name,
            data=data,
            provenance=provenance,
            license_record=license_record,
            extension=extension,
            media_type=media_type,
        )

    def _read_index(self, path: Path) -> Asset:
        return Asset.model_validate(self.repository._read(path))

    def list_assets(
        self, user_id: str, series_reference: str, kind: MediaKind | None = None
    ) -> list[Asset]:
        """List SFX, music, or both in deterministic name/ID order."""
        series = self._series(user_id, series_reference)
        kinds: tuple[MediaKind, ...] = (kind,) if kind else ("sfx", "music")
        result: list[Asset] = []
        for current_kind in kinds:
            root = self.workspace.series_dir(user_id, series.id) / current_kind
            for path in sorted(root.glob("*.json")):
                asset = self._read_index(path)
                if (
                    asset.user_id == user_id
                    and asset.series_id == series.id
                    and asset.library == current_kind
                    and asset.kind == current_kind
                ):
                    result.append(asset)
        return sorted(result, key=lambda asset: (asset.name.casefold(), asset.id))

    def list_sfx(self, user_id: str, series_reference: str) -> list[Asset]:
        "Return sfx."
        return self.list_assets(user_id, series_reference, "sfx")

    def list_music(self, user_id: str, series_reference: str) -> list[Asset]:
        "Return music."
        return self.list_assets(user_id, series_reference, "music")

    def get(
        self,
        user_id: str,
        series_reference: str,
        asset_id: str,
        kind: MediaKind | None = None,
    ) -> Asset:
        "Perform the get operation."
        series = self._series(user_id, series_reference)
        for current_kind in ((kind,) if kind else ("sfx", "music")):
            path = self._index_path(user_id, series.id, current_kind, asset_id)
            if path.exists():
                asset = self._read_index(path)
                if (
                    asset.user_id == user_id
                    and asset.series_id == series.id
                    and asset.library == current_kind
                ):
                    return asset
        raise NotFoundError(f"Media asset not found: {asset_id}")

    def load(self, asset: Asset) -> bytes:
        """Load and checksum-verify an asset through the owning user root."""
        return self.assets.load(asset)

    def process(
        self,
        user_id: str,
        series_reference: str,
        asset_id: str,
        *,
        kind: MediaKind,
        chain: EffectChain,
        name: str,
        provenance: ProvenanceRecord,
        license_record: LicenseRecord | None = None,
    ) -> Asset:
        """Apply a real FFmpeg effect chain and register the derived asset."""
        source = self.get(user_id, series_reference, asset_id, kind)
        data = self.load(source)
        with tempfile.TemporaryDirectory(prefix="toonforge-media-") as directory:
            input_path = Path(directory) / f"input{Path(source.path).suffix or '.wav'}"
            output_path = Path(directory) / "output.wav"
            input_path.write_bytes(data)
            from toonforge.audio_fx.apply import apply_chain

            apply_chain(input_path, chain, output_path)
            processed = output_path.read_bytes()
        return self.add(
            user_id,
            series_reference,
            kind=kind,
            name=name,
            data=processed,
            provenance=provenance,
            license_record=license_record or source.license,
            extension=".wav",
        )

    def process_sfx(
        self,
        user_id: str,
        series_reference: str,
        asset_id: str,
        *,
        chain: EffectChain,
        name: str,
        provenance: ProvenanceRecord,
        license_record: LicenseRecord | None = None,
    ) -> Asset:
        "Perform the process sfx operation."
        return self.process(
            user_id,
            series_reference,
            asset_id,
            kind="sfx",
            chain=chain,
            name=name,
            provenance=provenance,
            license_record=license_record,
        )
