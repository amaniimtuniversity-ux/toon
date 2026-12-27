"""Dependency-injected provider registry and entry-point plugin loading."""

from __future__ import annotations

import builtins
from collections.abc import Callable, Iterator
from importlib import metadata
from typing import Any

from toonforge.core.errors import AlreadyExistsError, NotFoundError, ProviderError
from toonforge.core.models import Capability, ProviderSpec

ProviderFactory = Callable[[], Any]


class ProviderRegistry:
    """Register provider instances or factories without global mutable state."""

    def __init__(self) -> None:
        self._providers: dict[str, tuple[ProviderSpec, ProviderFactory]] = {}

    def register(
        self, spec: ProviderSpec, factory: ProviderFactory, *, replace: bool = False
    ) -> None:
        "Perform the register operation."
        if spec.name in self._providers and not replace:
            raise AlreadyExistsError(f"Provider already registered: {spec.name}")
        self._providers[spec.name] = (spec, factory)

    def register_instance(
        self, spec: ProviderSpec, instance: Any, *, replace: bool = False
    ) -> None:
        "Perform the register instance operation."
        self.register(spec, lambda: instance, replace=replace)

    def get(self, name: str) -> Any:
        "Perform the get operation."
        if name not in self._providers:
            raise NotFoundError(f"Unknown provider: {name}")
        return self._providers[name][1]()

    def spec(self, name: str) -> ProviderSpec:
        "Perform the spec operation."
        if name not in self._providers:
            raise NotFoundError(f"Unknown provider: {name}")
        return self._providers[name][0]

    def list(self) -> builtins.list[ProviderSpec]:
        "Perform the list operation."
        return [self.spec(name) for name in sorted(self._providers)]

    def for_capability(self, capability: Capability) -> builtins.list[ProviderSpec]:
        "Perform the for capability operation."
        return [spec for spec in self.list() if capability in spec.capabilities]

    def load_entry_points(self, group: str = "toonforge.providers") -> int:
        """Load plugins through Python entry points; plugin failures are explicit."""
        loaded = 0
        for entry_point in metadata.entry_points(group=group):
            try:
                plugin = entry_point.load()
                if hasattr(plugin, "register_providers"):
                    plugin.register_providers(self)
                elif callable(plugin):
                    plugin(self)
                else:
                    raise ProviderError(f"Invalid provider plugin: {entry_point.name}")
                loaded += 1
            except Exception as exc:
                raise ProviderError(
                    f"Could not load provider plugin {entry_point.name}: {exc}"
                ) from exc
        return loaded

    def __iter__(self) -> Iterator[ProviderSpec]:
        return iter(self.list())
