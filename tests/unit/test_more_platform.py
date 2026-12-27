from __future__ import annotations

import base64

import pytest

from toonforge.accounts.vault import MasterKeyManager, SecretVault
from toonforge.core.errors import SecretVaultError
from toonforge.core.events import Event, EventBus
from toonforge.licensing.policy import PolicyEngine
from toonforge.observability.logging import configure_logging, get_logger, redact_secrets
from toonforge.providers.registry import ProviderRegistry
from toonforge.storage.workspace import Workspace


def test_event_bus_and_observability() -> None:
    bus = EventBus()
    seen = []
    bus.subscribe("progress", seen.append)
    bus.subscribe("*", seen.append)
    event = bus.publish("progress", {"percent": 50})
    assert isinstance(event, Event) and len(seen) == 2
    configure_logging("INFO")
    assert get_logger("test").name == "test"
    assert redact_secrets({"token": "x"}) == {"token": "[REDACTED]"}


def test_master_key_environment_and_invalid_vault(workspace: Workspace) -> None:
    key = base64.b64encode(b"k" * 32).decode()
    manager = MasterKeyManager(workspace, {"TOONFORGE_MASTER_KEY": key})
    assert manager.get() == b"k" * 32
    with pytest.raises(SecretVaultError):
        MasterKeyManager(workspace, {"TOONFORGE_MASTER_KEY": "bad"}).get()
    vault = SecretVault(workspace, manager)
    user_id = "12345678-1234-5678-1234-567812345678"
    vault.set(user_id, "x", "secret")
    assert vault.remove(user_id, "x") is True
    assert vault.remove(user_id, "x") is False


def test_plugin_entrypoint_loading(monkeypatch) -> None:
    registry = ProviderRegistry()

    class Entry:
        name = "plugin"

        def load(self):
            return lambda reg: reg.register_instance(
                __import__("toonforge.providers.mock", fromlist=["MockProvider"]).MockProvider.spec,
                object(),
            )

    monkeypatch.setattr(
        "toonforge.providers.registry.metadata.entry_points", lambda group: [Entry()]
    )
    assert registry.load_entry_points() == 1
    assert registry.list()


def test_license_asset_and_normalization() -> None:
    from toonforge.core.models import Asset, LicenseRecord, ProvenanceRecord

    asset = Asset(
        id="a",
        user_id="u",
        path="x",
        sha256="x",
        provenance=ProvenanceRecord(
            provider="p", model="m", license=LicenseRecord(identifier="CC BY-NC")
        ),
    )
    assert (
        PolicyEngine("commercial-safe").evaluate_asset(asset, commercial=True).decision == "block"
    )
    assert (
        PolicyEngine("personal").evaluate("custom/non-commercial", commercial=False).decision
        == "warn"
    )
    with pytest.raises(ValueError):
        PolicyEngine("bad")
