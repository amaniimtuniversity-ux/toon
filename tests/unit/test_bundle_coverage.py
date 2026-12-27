from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from toonforge.core.errors import AlreadyExistsError, BundleError
from toonforge.core.models import ProvenanceRecord, SeriesBible
from toonforge.library.bundle import SeriesBundleService
from toonforge.library.repository import LibraryRepository
from toonforge.storage.bundle import BundleReader, BundleWriter
from toonforge.storage.provenance import AssetStore
from toonforge.storage.workspace import Workspace


def _manifest(files: dict[str, bytes]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "format": "toonseries",
        "metadata": {},
        "files": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
    }


def _archive(
    path: Path,
    members: list[tuple[str, bytes]],
    *,
    manifest: dict[str, Any] | list[Any] | None = None,
    raw_manifest: bytes | None = None,
    include_manifest: bool = True,
) -> Path:
    files = dict(members)
    with zipfile.ZipFile(path, "w") as archive:
        if include_manifest:
            if raw_manifest is not None:
                data = raw_manifest
            elif manifest is None:
                data = json.dumps(_manifest(files)).encode()
            else:
                data = json.dumps(manifest).encode()
            archive.writestr("manifest.json", data)
        for name, data in members:
            archive.writestr(name, data)
    return path


def _rejected(path: Path, message: str) -> None:
    with pytest.raises(BundleError, match=message):
        BundleReader().read(path)


def test_bundle_reader_rejects_malformed_archives_and_manifests(tmp_path: Path) -> None:
    payload = b"{}"
    valid_files = {"payload.json": payload}
    _rejected(
        _archive(tmp_path / "no-manifest.zip", list(valid_files.items()), include_manifest=False),
        "no manifest",
    )
    with pytest.warns(UserWarning, match="Duplicate name"):
        duplicate = _archive(
            tmp_path / "duplicate.zip",
            [("payload.json", payload), ("payload.json", payload)],
        )
    _rejected(duplicate, "duplicate")
    _rejected(
        _archive(tmp_path / "list-manifest.zip", list(valid_files.items()), raw_manifest=b"[]"),
        "object",
    )
    unsupported = _manifest(valid_files)
    unsupported["format"] = "other"
    _rejected(
        _archive(tmp_path / "unsupported.zip", list(valid_files.items()), manifest=unsupported),
        "Unsupported",
    )
    _rejected(
        _archive(
            tmp_path / "no-checksums.zip",
            list(valid_files.items()),
            manifest={"schema_version": 1, "format": "toonseries"},
        ),
        "checksums",
    )
    bad_checksum_type = _manifest(valid_files)
    bad_checksum_type["files"] = {"payload.json": 1}
    _rejected(
        _archive(
            tmp_path / "bad-checksum-type.zip",
            list(valid_files.items()),
            manifest=bad_checksum_type,
        ),
        "strings",
    )
    missing_member = _manifest(valid_files)
    missing_member["files"] = {"missing.json": hashlib.sha256(payload).hexdigest()}
    _rejected(
        _archive(
            tmp_path / "missing-member.zip", list(valid_files.items()), manifest=missing_member
        ),
        "Missing or invalid",
    )
    _rejected(
        _archive(
            tmp_path / "extra-member.zip",
            [("payload.json", payload), ("extra.json", b"extra")],
            manifest=_manifest(valid_files),
        ),
        "Unchecksummed",
    )
    unsafe_manifest = _manifest(valid_files)
    unsafe_manifest["files"] = {"../escape": hashlib.sha256(payload).hexdigest()}
    _rejected(
        _archive(
            tmp_path / "unsafe-manifest.zip", list(valid_files.items()), manifest=unsafe_manifest
        ),
        "Invalid bundle path",
    )
    bad_zip = tmp_path / "bad.zip"
    bad_zip.write_text("not a zip", encoding="utf-8")
    _rejected(bad_zip, "Invalid bundle")

    symlink_path = tmp_path / "symlink.zip"
    with zipfile.ZipFile(symlink_path, "w") as archive:
        archive.writestr("manifest.json", json.dumps(_manifest(valid_files)))
        info = zipfile.ZipInfo("payload.json")
        info.external_attr = 0o120000
        archive.writestr(info, payload)
    _rejected(symlink_path, "Symlink")


def _rewrite_payload(source: Path, destination: Path, mutator) -> Path:
    manifest, files = BundleReader().read(source)
    payload = json.loads(files["payload.json"])
    mutator(payload)
    files["payload.json"] = json.dumps(payload).encode()
    BundleWriter().write(destination, files, manifest["metadata"])
    return destination


def test_series_bundle_rejects_payload_and_asset_errors(
    tmp_path: Path, accounts, repository
) -> None:
    user = accounts.register("bundle-errors", "abcdefghijkl1")
    series = repository.create_series(user.id, "Bundle Errors", SeriesBible(title="Bundle Errors"))
    asset = AssetStore(repository.workspace).save(
        user.id,
        b"asset bytes",
        series_id=series.id,
        provenance=ProvenanceRecord(provider="mock", model="test"),
        extension=".txt",
    )
    service = SeriesBundleService(repository)
    source = service.export(user.id, series.id, tmp_path / "valid.toonseries")
    other = LibraryRepository(
        Workspace(repository.workspace.root.parent / "other-workspace").ensure()
    )
    other_service = SeriesBundleService(other)

    invalid_json = tmp_path / "invalid-json.toonseries"
    BundleWriter().write(invalid_json, {"payload.json": b"not json"}, {})
    with pytest.raises(BundleError, match="payload.json"):
        other_service.import_bundle(user.id, invalid_json)

    unsupported = _rewrite_payload(
        source, tmp_path / "unsupported.toonseries", lambda value: value.update(schema_version=2)
    )
    with pytest.raises(BundleError, match="Unsupported"):
        other_service.import_bundle(user.id, unsupported)

    invalid_assets = _rewrite_payload(
        source, tmp_path / "invalid-assets.toonseries", lambda value: value.update(assets={})
    )
    with pytest.raises(BundleError, match="invalid types"):
        other_service.import_bundle(user.id, invalid_assets)

    wrong_series = _rewrite_payload(
        source,
        tmp_path / "wrong-series.toonseries",
        lambda value: value["assets"][0].update(series_id="other-series"),
    )
    with pytest.raises(BundleError, match="series mismatch"):
        other_service.import_bundle(user.id, wrong_series)

    missing_asset = _rewrite_payload(
        source, tmp_path / "missing-asset.toonseries", lambda value: value.update(asset_paths={})
    )
    with pytest.raises(BundleError, match="missing"):
        other_service.import_bundle(user.id, missing_asset)

    checksum_path = tmp_path / "checksum.toonseries"
    manifest, files = BundleReader().read(source)
    payload = json.loads(files["payload.json"])
    member = payload["asset_paths"][asset.id]
    files[member] = b"tampered"
    BundleWriter().write(checksum_path, files, manifest["metadata"])
    with pytest.raises(BundleError, match="checksum mismatch"):
        other_service.import_bundle(user.id, checksum_path)

    invalid_records = _rewrite_payload(
        source, tmp_path / "invalid-records.toonseries", lambda value: value.update(characters={})
    )
    with pytest.raises(BundleError, match="Invalid series payload"):
        other_service.import_bundle(user.id, invalid_records)

    (repository.workspace.root / asset.path).unlink()
    with pytest.raises(BundleError, match="cannot be exported"):
        service.export(user.id, series.id, tmp_path / "missing-export.toonseries")


def test_series_bundle_rejects_duplicate_series_and_name(
    tmp_path: Path, accounts, repository
) -> None:
    user = accounts.register("duplicate-bundle", "abcdefghijkl1")
    series = repository.create_series(user.id, "Duplicate", SeriesBible(title="Duplicate"))
    other = LibraryRepository(
        Workspace(repository.workspace.root.parent / "duplicate-other").ensure()
    )
    service = SeriesBundleService(other)
    payload = {"schema_version": 1, "series": series.model_dump(mode="json")}

    def write(path: Path, value: dict[str, Any]) -> Path:
        BundleWriter().write(path, {"payload.json": json.dumps(value).encode()}, {})
        return path

    first = write(tmp_path / "first.toonseries", payload)
    service.import_bundle(user.id, first)
    with pytest.raises(AlreadyExistsError, match="already exists"):
        service.import_bundle(user.id, first)
    changed = dict(payload)
    changed["series"] = dict(payload["series"], id="series_different")
    second = write(tmp_path / "second.toonseries", changed)
    with pytest.raises(AlreadyExistsError, match="name already exists"):
        service.import_bundle(user.id, second)
