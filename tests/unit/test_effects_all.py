from __future__ import annotations

from pathlib import Path

import pytest

from toonforge.audio_fx.apply import apply_chain
from toonforge.audio_fx.compiler import compile_chain
from toonforge.core.models import EffectChain, EffectNode, EffectType
from toonforge.providers.mock import write_mock_wav


@pytest.mark.ffmpeg
@pytest.mark.parametrize("kind", list(EffectType))
def test_every_audio_effect_executes(kind: EffectType, tmp_path: Path) -> None:
    parameters = {
        EffectType.PITCH_SHIFT: {"ratio": 1.2},
        EffectType.TEMPO: {"ratio": 1.1},
        EffectType.VOLUME: {"gain_db": -3},
        EffectType.LOW_PASS: {"frequency": 5000},
        EffectType.HIGH_PASS: {"frequency": 100},
        EffectType.EQ: {"frequency": 1000, "gain_db": 2, "width": 1},
        EffectType.ECHO: {"delay_ms": 30, "decay": 0.2},
        EffectType.REVERB: {"delay_ms": 30, "decay": 0.2},
        EffectType.CHORUS: {"rate_hz": 1, "depth_ms": 2},
        EffectType.FLANGER: {"rate_hz": 1, "depth_ms": 2},
        EffectType.RING_MOD: {"frequency_hz": 20, "depth": 0.5},
        EffectType.TREMOLO: {"frequency_hz": 5, "depth": 0.5},
        EffectType.TELEPHONE: {},
        EffectType.RADIO: {},
        EffectType.WHISPER: {"intensity": 0.5},
        EffectType.DISTORTION: {"drive": 5, "mix": 0.5},
        EffectType.BITCRUSH: {"bits": 4, "mix": 0.5},
        EffectType.NOISE_GATE: {"threshold_db": -40, "ratio": 4, "attack_ms": 5, "release_ms": 50},
        EffectType.COMPRESSOR: {
            "threshold_db": -18,
            "ratio": 4,
            "attack_ms": 10,
            "release_ms": 100,
            "makeup_db": 2,
        },
        EffectType.NORMALIZE: {"target_lufs": -16, "true_peak": -1.5},
    }[kind]
    chain = EffectChain(nodes=[EffectNode(kind=kind, parameters=parameters)])
    source = write_mock_wav(tmp_path / f"{kind.value}-in.wav", seconds=0.2)
    output = apply_chain(source, chain, tmp_path / f"{kind.value}-out.wav")
    assert output.exists() and output.stat().st_size > 44, compile_chain(chain)
