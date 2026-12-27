from __future__ import annotations

import pytest

from toonforge.core.errors import AlreadyExistsError, NotFoundError, ProviderError
from toonforge.core.models import Capability, ProviderSpec
from toonforge.providers.registry import ProviderRegistry


def test_registry_duplicate_and_invalid_plugin(monkeypatch) -> None:
    registry = ProviderRegistry()
    spec = ProviderSpec(name="x", capabilities=[Capability.TEXT])
    registry.register_instance(spec, object())
    with pytest.raises(AlreadyExistsError):
        registry.register_instance(spec, object())
    with pytest.raises(NotFoundError):
        registry.get("missing")
    with pytest.raises(NotFoundError):
        registry.spec("missing")

    class BadEntry:
        name = "bad"

        def load(self):
            return object()

    monkeypatch.setattr(
        "toonforge.providers.registry.metadata.entry_points", lambda group: [BadEntry()]
    )
    with pytest.raises(ProviderError):
        registry.load_entry_points()


def test_provider_subpackage_imports() -> None:
    import toonforge.providers.audio
    import toonforge.providers.image
    import toonforge.providers.llm
    import toonforge.providers.tts
    import toonforge.providers.video
    import toonforge.providers.voicedesign

    assert toonforge.providers.llm.TextGenerator
