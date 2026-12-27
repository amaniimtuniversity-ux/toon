"""Safe ranges and adversarial-input validation for effect nodes."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError as PydanticValidationError

from toonforge.core.errors import EffectValidationError
from toonforge.core.models import (
    EffectChain,
    EffectNode,
    EffectType,
    VisualEffectChain,
    VisualEffectNode,
    VisualEffectType,
)

# parameter: (minimum, maximum, default)
LIMITS: dict[EffectType, dict[str, tuple[float, float, float]]] = {
    EffectType.PITCH_SHIFT: {"ratio": (0.5, 2.0, 1.0)},
    EffectType.TEMPO: {"ratio": (0.5, 2.0, 1.0)},
    EffectType.VOLUME: {"gain_db": (-60.0, 20.0, 0.0)},
    EffectType.LOW_PASS: {"frequency": (20.0, 18000.0, 8000.0)},
    EffectType.HIGH_PASS: {"frequency": (20.0, 18000.0, 80.0)},
    EffectType.EQ: {
        "frequency": (20.0, 18000.0, 1000.0),
        "gain_db": (-24.0, 24.0, 0.0),
        "width": (0.1, 10.0, 1.0),
    },
    EffectType.ECHO: {"delay_ms": (1.0, 5000.0, 120.0), "decay": (0.0, 0.95, 0.4)},
    EffectType.REVERB: {"delay_ms": (10.0, 200.0, 60.0), "decay": (0.0, 0.9, 0.3)},
    EffectType.CHORUS: {"rate_hz": (0.1, 10.0, 1.5), "depth_ms": (0.1, 20.0, 2.5)},
    EffectType.FLANGER: {"rate_hz": (0.1, 10.0, 0.5), "depth_ms": (0.1, 10.0, 2.0)},
    EffectType.RING_MOD: {"frequency_hz": (1.0, 2000.0, 30.0), "depth": (0.0, 1.0, 0.8)},
    EffectType.TREMOLO: {"frequency_hz": (0.1, 20.0, 5.0), "depth": (0.0, 1.0, 0.5)},
    EffectType.TELEPHONE: {},
    EffectType.RADIO: {},
    EffectType.WHISPER: {"intensity": (0.0, 1.0, 0.7)},
    EffectType.DISTORTION: {"drive": (1.0, 100.0, 10.0), "mix": (0.0, 1.0, 0.5)},
    EffectType.BITCRUSH: {"bits": (1.0, 16.0, 4.0), "mix": (0.0, 1.0, 0.7)},
    EffectType.NOISE_GATE: {
        "threshold_db": (-100.0, 0.0, -40.0),
        "ratio": (1.0, 20.0, 8.0),
        "attack_ms": (0.1, 1000.0, 5.0),
        "release_ms": (1.0, 5000.0, 100.0),
    },
    EffectType.COMPRESSOR: {
        "threshold_db": (-60.0, 0.0, -18.0),
        "ratio": (1.0, 20.0, 4.0),
        "attack_ms": (0.1, 100.0, 10.0),
        "release_ms": (1.0, 1000.0, 100.0),
        "makeup_db": (0.0, 24.0, 0.0),
    },
    EffectType.NORMALIZE: {"target_lufs": (-30.0, -5.0, -16.0), "true_peak": (-3.0, -0.1, -1.5)},
}

VISUAL_LIMITS: dict[VisualEffectType, dict[str, tuple[float, float, float]]] = {
    VisualEffectType.FADE: {"duration": (0.0, 30.0, 1.0), "start": (0.0, 3600.0, 0.0)},
    VisualEffectType.SHAKE: {"amplitude": (0.0, 100.0, 10.0), "frequency": (0.1, 30.0, 5.0)},
    VisualEffectType.ZOOM: {"amount": (0.0, 3.0, 0.2), "duration": (0.1, 120.0, 2.0)},
    VisualEffectType.COLOR_GRADE: {
        "saturation": (0.0, 3.0, 1.0),
        "contrast": (0.0, 3.0, 1.0),
        "brightness": (-1.0, 1.0, 0.0),
    },
    VisualEffectType.VIGNETTE: {"angle": (0.0, 180.0, 45.0), "mode": (0.0, 1.0, 0.5)},
    VisualEffectType.SPEED_RAMP: {"factor": (0.1, 4.0, 2.0), "duration": (0.1, 120.0, 1.0)},
}


def _number(value: Any, name: str, minimum: float, maximum: float, clamp: bool) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise EffectValidationError(f"{name} must be numeric")
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        raise EffectValidationError(f"{name} must be finite")
    if number < minimum or number > maximum:
        if not clamp:
            raise EffectValidationError(f"{name}={number} is outside [{minimum}, {maximum}]")
        number = min(maximum, max(minimum, number))
    return number


def _validate_nodes(
    nodes: list[EffectNode] | list[VisualEffectNode],
    limits: Mapping[Any, Mapping[str, tuple[float, float, float]]],
    clamp: bool,
) -> None:
    for node in nodes:
        kind = node.kind
        if kind not in limits:
            raise EffectValidationError(f"Unsupported effect kind: {kind}")
        allowed = limits[kind]
        unknown = set(node.parameters) - set(allowed)
        if unknown:
            raise EffectValidationError(f"Unknown parameters for {kind.value}: {sorted(unknown)}")
        for name, value in node.parameters.items():
            minimum, maximum, _ = allowed[name]
            _number(value, f"{kind.value}.{name}", minimum, maximum, clamp)


def validate_chain(chain: EffectChain, *, clamp: bool = False) -> EffectChain:
    """Validate a chain, optionally clamping out-of-range numeric parameters."""
    _validate_nodes(chain.nodes, LIMITS, clamp)
    if clamp:
        nodes: list[EffectNode] = []
        for node in chain.nodes:
            parameters: dict[str, float | int | bool | str] = {}
            for name, value in node.parameters.items():
                minimum, maximum, _ = LIMITS[node.kind][name]
                parameters[name] = _number(value, name, minimum, maximum, True)
            nodes.append(EffectNode(kind=node.kind, parameters=parameters))
        return EffectChain(nodes=nodes)
    return chain


def validate_visual_chain(chain: VisualEffectChain, *, clamp: bool = False) -> VisualEffectChain:
    """Validate visual effect parameters with the same safety policy."""
    _validate_nodes(chain.nodes, VISUAL_LIMITS, clamp)
    if not clamp:
        return chain
    nodes: list[VisualEffectNode] = []
    for node in chain.nodes:
        parameters: dict[str, float | int | bool | str] = {}
        for name, value in node.parameters.items():
            minimum, maximum, _ = VISUAL_LIMITS[node.kind][name]
            parameters[name] = _number(value, name, minimum, maximum, True)
        nodes.append(VisualEffectNode(kind=node.kind, parameters=parameters))
    return VisualEffectChain(nodes=nodes)


def parse_chain(value: Mapping[str, Any] | EffectChain, *, clamp: bool = False) -> EffectChain:
    """Parse untrusted JSON-like data and apply the validation policy."""
    try:
        chain = value if isinstance(value, EffectChain) else EffectChain.model_validate(value)
    except PydanticValidationError as exc:
        raise EffectValidationError(f"Invalid effect chain: {exc}") from exc
    return validate_chain(chain, clamp=clamp)
