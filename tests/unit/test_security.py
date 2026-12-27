from __future__ import annotations

import time
import zipfile
from pathlib import Path

import pytest

from toonforge.accounts.service import AccountService
from toonforge.accounts.session_store import SessionStore
from toonforge.core.errors import AuthenticationError, ProviderError, ValidationError
from toonforge.core.models import Asset, ProvenanceRecord
from toonforge.providers.reliability import ProviderRunner, RetryPolicy
from toonforge.storage.provenance import AssetStore
from toonforge.storage.workspace import Workspace


def test_session_store_encrypted_roundtrip_and_tamper(workspace: Workspace) -> None:
    store = SessionStore(workspace)
    store.save("raw-token-value")
    assert store.load() == "raw-token-value"
    assert "raw-token-value" not in store.path.read_text()
    store.path.write_text("not encrypted", encoding="utf-8")
    with pytest.raises(AuthenticationError):
        store.load()
    store.clear()
    assert not store.path.exists()


def test_asset_read_cannot_escape_user_root(workspace: Workspace) -> None:
    user_id = "12345678-1234-5678-1234-567812345678"
    asset = Asset(
        id="a",
        user_id=user_id,
        path="users/other/file.txt",
        sha256="x",
        provenance=ProvenanceRecord(provider="p", model="m"),
    )
    with pytest.raises(ValidationError):
        AssetStore(workspace).load(asset)


def test_account_delete_export_excludes_secrets(workspace: Workspace, tmp_path: Path) -> None:
    service = AccountService(workspace)
    user = service.register("delete-user", "abcdefghijkl1")
    service.vault.set(user.id, "groq", "supersecret")
    (workspace.user_dir(user.id) / "series").mkdir(parents=True, exist_ok=True)
    (workspace.user_dir(user.id) / "series" / "public.txt").write_text("public")
    token = service.create_session(user.id)
    destination = tmp_path / "export.zip"
    service.delete_user(token, destination)
    with zipfile.ZipFile(destination) as archive:
        names = archive.namelist()
        assert "series/public.txt" in names
        assert "secrets.enc" not in names
        assert b"supersecret" not in b"".join(archive.read(name) for name in names)
    assert not workspace.user_dir(user.id).exists()


def test_provider_timeout_and_error_redaction() -> None:
    runner = ProviderRunner(
        retry=RetryPolicy(max_retries=0, jitter=False), timeout_seconds=0.02, sleeper=lambda _: None
    )
    spec = __import__(
        "toonforge.core.models", fromlist=["ProviderSpec", "Capability"]
    ).ProviderSpec(
        name="slow",
        capabilities=[__import__("toonforge.core.models", fromlist=["Capability"]).Capability.TEXT],
    )

    def slow(_name: str) -> str:
        time.sleep(0.1)
        return "late"

    with pytest.raises(ProviderError):
        runner.execute(
            __import__("toonforge.core.models", fromlist=["Capability"]).Capability.TEXT,
            [spec],
            slow,
        )
    runner = ProviderRunner(retry=RetryPolicy(max_retries=0, jitter=False), sleeper=lambda _: None)

    def bad(_name: str) -> str:
        raise ProviderError("api_key=supersecret")

    with pytest.raises(ProviderError) as error:
        runner.execute(
            __import__("toonforge.core.models", fromlist=["Capability"]).Capability.TEXT,
            [spec],
            bad,
        )
    assert "supersecret" not in str(error.value)
