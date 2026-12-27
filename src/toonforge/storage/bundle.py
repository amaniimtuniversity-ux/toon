"""Safe, checksummed .toonseries bundle primitives."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from toonforge.core.errors import BundleError, ValidationError
from toonforge.core.paths import safe_relative_path


class BundleWriter:
    """Write a ZIP containing JSON/data files and a SHA-256 manifest."""

    def write(self, destination: Path, files: dict[str, bytes], metadata: dict[str, Any]) -> None:
        "Perform the write operation."
        destination.parent.mkdir(parents=True, exist_ok=True)
        manifest_files: dict[str, str] = {}
        for name, data in files.items():
            safe_relative_path(name)
            manifest_files[name] = hashlib.sha256(data).hexdigest()
        manifest = {
            "schema_version": 1,
            "format": "toonseries",
            "metadata": metadata,
            "files": manifest_files,
        }
        with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(
                "manifest.json", json.dumps(manifest, ensure_ascii=False, sort_keys=True)
            )
            for name, data in files.items():
                archive.writestr(name, data)


class BundleReader:
    """Validate ZIP paths and checksums before returning any payload."""

    def read(self, source: Path) -> tuple[dict[str, Any], dict[str, bytes]]:
        "Perform the read operation."
        try:
            with zipfile.ZipFile(source) as archive:
                names = archive.namelist()
                if len(names) != len(set(names)):
                    raise BundleError("Bundle contains duplicate member names")
                if "manifest.json" not in names:
                    raise BundleError("Bundle has no manifest.json")
                total_size = 0
                for info in archive.infolist():
                    name = info.filename
                    path = PurePosixPath(name)
                    if (
                        path.is_absolute()
                        or "\\" in name
                        or any(part in {"..", "", "."} for part in path.parts)
                        or PureWindowsPath(name).drive
                    ):
                        raise BundleError(f"Unsafe bundle path: {name}")
                    if info.external_attr & 0o170000 == 0o120000:
                        raise BundleError(f"Symlink entries are not allowed: {name}")
                    if info.file_size > 100 * 1024 * 1024:
                        raise BundleError(f"Bundle member is too large: {name}")
                    total_size += info.file_size
                    if total_size > 250 * 1024 * 1024:
                        raise BundleError("Bundle expands beyond the 250 MB safety limit")
                manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
                if not isinstance(manifest, dict):
                    raise BundleError("Bundle manifest must be an object")
                if manifest.get("format") != "toonseries" or manifest.get("schema_version") != 1:
                    raise BundleError("Unsupported bundle format or schema")
                expected = manifest.get("files")
                if not isinstance(expected, dict):
                    raise BundleError("Bundle manifest has no file checksums")
                files: dict[str, bytes] = {}
                for name, checksum in expected.items():
                    if not isinstance(name, str) or not isinstance(checksum, str):
                        raise BundleError("Bundle checksum entries must be strings")
                    safe_relative_path(name)
                    if name not in names or name == "manifest.json":
                        raise BundleError(f"Missing or invalid bundle member: {name}")
                    data = archive.read(name)
                    if hashlib.sha256(data).hexdigest() != checksum:
                        raise BundleError(f"Checksum mismatch: {name}")
                    files[name] = data
                extra = set(names) - set(expected) - {"manifest.json"}
                if extra:
                    raise BundleError(f"Unchecksummed bundle members: {sorted(extra)}")
                return manifest, files
        except BundleError:
            raise
        except ValidationError as exc:
            raise BundleError(f"Invalid bundle path: {exc}") from exc
        except (
            zipfile.BadZipFile,
            KeyError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            OSError,
            RuntimeError,
            NotImplementedError,
        ) as exc:
            raise BundleError(f"Invalid bundle: {exc}") from exc
