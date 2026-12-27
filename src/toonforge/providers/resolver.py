"""Hardware-, preference-, internet-, and credential-aware provider resolution."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from toonforge.config.schema import ProviderPreference
from toonforge.core.models import Capability, ProviderKind, ProviderSpec
from toonforge.env.hardware import HardwareInfo


@dataclass(frozen=True)
class ProviderChoice:
    "Public contract for ProviderChoice."

    spec: ProviderSpec
    feasible: bool
    reason: str


@dataclass(frozen=True)
class ProviderResolution:
    "Public contract for ProviderResolution."

    capability: Capability
    choices: list[ProviderChoice]
    explanation: str

    @property
    def chain(self) -> list[ProviderSpec]:
        "Perform the chain operation."
        return [choice.spec for choice in self.choices if choice.feasible]


class ProviderResolver:
    """Return an ordered fallback chain and a human-readable explanation.

    Preferences are ordered by the caller. An enabled preference moves a provider
    ahead of ordinary candidates, while a disabled preference makes it explicitly
    infeasible. Hardware and credentials are still checked for every candidate.
    """

    def __init__(
        self,
        registry: object,
        hardware: HardwareInfo,
        secret_getter: Callable[[str], str | None] | None = None,
    ) -> None:
        self.registry = registry
        self.hardware = hardware
        self.secret_getter = secret_getter or (lambda _provider: None)

    def _feasibility(
        self, spec: ProviderSpec, preference: ProviderPreference | None = None
    ) -> tuple[bool, str]:
        if preference is not None and not preference.enabled:
            return False, "skipped: disabled by provider preference"
        if spec.kind == ProviderKind.MOCK:
            return True, "deterministic mock; no external resources required"
        if spec.resources.needs_internet and not self.hardware.internet:
            return False, "skipped: internet is unavailable"
        if spec.requires_api_key and not self.secret_getter(spec.name):
            return False, f"skipped: {spec.name.upper()}_API_KEY is not set in the user vault"
        resources = spec.resources
        if resources.needs_gpu and not self.hardware.gpus:
            return False, f"skipped: {spec.name} needs a GPU, you have 0"
        if resources.vram_gb:
            available = max((gpu.vram_gb for gpu in self.hardware.gpus), default=0)
            if available < resources.vram_gb:
                return (
                    False,
                    f"skipped: {spec.name} needs {resources.vram_gb:g}GB VRAM, you have {available:g}GB",
                )
        if resources.ram_gb > self.hardware.ram_gb:
            return (
                False,
                f"skipped: {spec.name} needs {resources.ram_gb:g}GB RAM, you have {self.hardware.ram_gb:g}GB",
            )
        if resources.disk_gb > self.hardware.disk_gb:
            return (
                False,
                f"skipped: {spec.name} needs {resources.disk_gb:g}GB disk, you have {self.hardware.disk_gb:g}GB free",
            )
        return True, f"feasible on {self.hardware.profile.value}"

    def resolve(
        self,
        capability: Capability,
        *,
        preferred: str | None = None,
        candidates: Iterable[ProviderSpec] | None = None,
        preferences: Iterable[ProviderPreference] | None = None,
    ) -> ProviderResolution:
        "Perform the resolve operation."
        specs = list(candidates) if candidates is not None else self.registry.for_capability(capability)  # type: ignore[attr-defined]
        preference_list = list(preferences or ())
        preference_by_name = {preference.provider: preference for preference in preference_list}
        preference_rank = {
            preference.provider: index for index, preference in enumerate(preference_list)
        }

        def order(spec: ProviderSpec) -> tuple[int, int]:
            "Perform the order operation."
            preference = preference_by_name.get(spec.name)
            if preference is not None:
                if not preference.enabled:
                    return (3, preference_rank[spec.name])
                return (0, preference_rank[spec.name])
            if spec.name == preferred:
                return (0, -1)
            if spec.kind == ProviderKind.MOCK:
                return (2, 0)
            return (1, 0)

        specs.sort(key=order)
        choices: list[ProviderChoice] = []
        reasons: list[str] = []
        for spec in specs:
            preference = preference_by_name.get(spec.name)
            feasible, reason = self._feasibility(spec, preference)
            if preference is not None and preference.enabled:
                reason += f"; enabled preference rank {preference_rank[spec.name] + 1}"
            choices.append(ProviderChoice(spec, feasible, reason))
            reasons.append(f"{spec.name}: {reason}")
        chain = [choice.spec.name for choice in choices if choice.feasible]
        explanation = f"{capability.value} on {self.hardware.profile.value}: " + "; ".join(reasons)
        if not chain:
            explanation += "; no feasible provider"
        else:
            explanation += f"; fallback order: {', '.join(chain)}"
        return ProviderResolution(capability=capability, choices=choices, explanation=explanation)
