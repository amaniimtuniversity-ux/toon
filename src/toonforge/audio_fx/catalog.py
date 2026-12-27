"""Built-in, versionable effect preset catalog."""

from __future__ import annotations

from toonforge.core.models import EffectChain, EffectNode, EffectPreset, EffectType


def _preset(name: str, nodes: list[EffectNode]) -> EffectPreset:
    slug = name.lower().replace(" ", "-")
    return EffectPreset(
        id=f"builtin-{slug}",
        series_id="builtin",
        name=name,
        chain=EffectChain(nodes=nodes),
        is_builtin=True,
    )


def builtin_presets() -> list[EffectPreset]:
    """Return fresh model instances so callers cannot mutate global state."""
    return [
        _preset(
            "Robot", [EffectNode(kind=EffectType.RING_MOD), EffectNode(kind=EffectType.COMPRESSOR)]
        ),
        _preset("Radio", [EffectNode(kind=EffectType.RADIO), EffectNode(kind=EffectType.BITCRUSH)]),
        _preset(
            "Cave echo", [EffectNode(kind=EffectType.REVERB), EffectNode(kind=EffectType.ECHO)]
        ),
        _preset("Chipmunk", [EffectNode(kind=EffectType.PITCH_SHIFT, parameters={"ratio": 1.5})]),
        _preset(
            "Deep monster",
            [
                EffectNode(kind=EffectType.PITCH_SHIFT, parameters={"ratio": 0.65}),
                EffectNode(kind=EffectType.COMPRESSOR),
            ],
        ),
        _preset(
            "Old grandma",
            [
                EffectNode(kind=EffectType.PITCH_SHIFT, parameters={"ratio": 1.25}),
                EffectNode(kind=EffectType.TEMPO, parameters={"ratio": 0.9}),
                EffectNode(kind=EffectType.LOW_PASS),
            ],
        ),
        _preset(
            "Walkie-talkie",
            [
                EffectNode(kind=EffectType.TELEPHONE),
                EffectNode(kind=EffectType.BITCRUSH),
                EffectNode(kind=EffectType.NOISE_GATE),
            ],
        ),
    ]


def get_builtin(name_or_id: str) -> EffectPreset:
    "Return builtin."
    normalized = name_or_id.casefold()
    for preset in builtin_presets():
        if normalized in {preset.name.casefold(), preset.id.casefold()}:
            return preset
    raise KeyError(name_or_id)
