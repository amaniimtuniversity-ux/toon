from __future__ import annotations

import wave
from pathlib import Path

import pytest

from toonforge.audio_fx.apply import apply_chain, measure_loudness, wav_duration
from toonforge.audio_fx.catalog import builtin_presets
from toonforge.audio_fx.compiler import compile_chain, compile_visual_chain
from toonforge.audio_fx.natural_language import chain_from_natural_language
from toonforge.audio_fx.validator import parse_chain, validate_chain, validate_visual_chain
from toonforge.core.errors import EffectValidationError
from toonforge.core.models import (
    EffectChain,
    EffectNode,
    EffectType,
    VisualEffectChain,
    VisualEffectNode,
    VisualEffectType,
)
from toonforge.providers.mock import MockProvider, write_mock_wav


def test_validation_clamping_and_adversarial_output() -> None:
    chain = EffectChain(nodes=[EffectNode(kind=EffectType.VOLUME, parameters={"gain_db": 1000})])
    with pytest.raises(EffectValidationError):
        validate_chain(chain)
    clamped = validate_chain(chain, clamp=True)
    assert clamped.nodes[0].parameters["gain_db"] == 20
    with pytest.raises(EffectValidationError):
        parse_chain({"nodes": [{"kind": "not-real", "parameters": {}}]})
    with pytest.raises(EffectValidationError):
        parse_chain({"nodes": [{"kind": "volume", "parameters": {"unknown": 2}}]})
    with pytest.raises(EffectValidationError):
        parse_chain({"nodes": [{"kind": "volume", "parameters": {"gain_db": "hot"}}]})


def test_golden_filtergraphs() -> None:
    chain = EffectChain(
        nodes=[
            EffectNode(kind=EffectType.VOLUME, parameters={"gain_db": -6}),
            EffectNode(kind=EffectType.TEMPO, parameters={"ratio": 0.9}),
        ]
    )
    assert compile_chain(chain) == "volume=-6dB,atempo=0.9"
    assert "asetrate=44100*1.500000" in compile_chain(
        EffectChain(nodes=[EffectNode(kind=EffectType.PITCH_SHIFT, parameters={"ratio": 1.5})])
    )
    visual = VisualEffectChain(
        nodes=[VisualEffectNode(kind=VisualEffectType.COLOR_GRADE, parameters={"saturation": 1.2})]
    )
    assert compile_visual_chain(visual) == "eq=saturation=1.2:contrast=1:brightness=0"
    with pytest.raises(EffectValidationError):
        validate_visual_chain(
            VisualEffectChain(
                nodes=[VisualEffectNode(kind=VisualEffectType.FADE, parameters={"duration": -1})]
            )
        )


@pytest.mark.ffmpeg
def test_real_ffmpeg_all_builtin_presets(tmp_path: Path) -> None:
    source = write_mock_wav(tmp_path / "input.wav", seconds=0.5, frequency=440)
    for preset in builtin_presets():
        output = apply_chain(source, preset.chain, tmp_path / f"{preset.id}.wav")
        assert output.exists() and output.stat().st_size > 44
        duration = wav_duration(output)
        assert duration > 0.05
        with wave.open(str(output), "rb") as audio:
            assert audio.getnchannels() == 1
            frames = audio.readframes(audio.getnframes())
            assert (
                max(
                    abs(int.from_bytes(frames[i : i + 2], "little", signed=True))
                    for i in range(0, len(frames), 2)
                )
                <= 32767
            )
        loudness = measure_loudness(output)
        assert loudness["integrated_lufs"] < 0


def test_natural_language_effect_validation() -> None:
    chain = chain_from_natural_language(MockProvider(), "make it sound like a robot in a tunnel")
    assert chain.nodes[0].kind == EffectType.RING_MOD
    assert compile_chain(chain)
