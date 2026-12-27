"""Deterministic FFmpeg audio and video filtergraph compilation."""

from __future__ import annotations

from toonforge.audio_fx.validator import validate_chain, validate_visual_chain
from toonforge.core.models import (
    EffectChain,
    EffectNode,
    EffectType,
    VisualEffectChain,
    VisualEffectType,
)


def _fmt(value: float | int | bool | str) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:.6f}".rstrip("0").rstrip(".")
    return str(value)


def _params(node: EffectNode, name: str, default: float) -> float | int | bool | str:
    return node.parameters.get(name, default)


def compile_chain(chain: EffectChain, *, sample_rate: int = 44100) -> str:
    """Compile an validated chain to a deterministic ``-af`` filtergraph."""
    if sample_rate < 8000 or sample_rate > 192000:
        raise ValueError("Unsupported sample rate")
    validate_chain(chain)
    filters: list[str] = []
    for node in chain.nodes:
        kind = node.kind
        if kind == EffectType.PITCH_SHIFT:
            ratio = float(_params(node, "ratio", 1.0))
            filters.append(
                f"aresample={sample_rate},asetrate={sample_rate}*{ratio:.6f},aresample={sample_rate},atempo={1/ratio:.6f}"
            )
        elif kind == EffectType.TEMPO:
            filters.append(f"atempo={_fmt(_params(node, 'ratio', 1.0))}")
        elif kind == EffectType.VOLUME:
            filters.append(f"volume={_fmt(_params(node, 'gain_db', 0.0))}dB")
        elif kind == EffectType.LOW_PASS:
            filters.append(f"lowpass=f={_fmt(_params(node, 'frequency', 8000.0))}")
        elif kind == EffectType.HIGH_PASS:
            filters.append(f"highpass=f={_fmt(_params(node, 'frequency', 80.0))}")
        elif kind == EffectType.EQ:
            filters.append(
                f"equalizer=f={_fmt(_params(node, 'frequency', 1000.0))}:width_type=h:width={_fmt(_params(node, 'width', 1.0))}:g={_fmt(_params(node, 'gain_db', 0.0))}"
            )
        elif kind == EffectType.ECHO:
            filters.append(
                f"aecho=0.8:0.88:{_fmt(_params(node, 'delay_ms', 120.0))}:{_fmt(_params(node, 'decay', 0.4))}"
            )
        elif kind == EffectType.REVERB:
            filters.append(
                f"aecho=0.8:0.9:{_fmt(_params(node, 'delay_ms', 60.0))}:{_fmt(_params(node, 'decay', 0.3))}"
            )
        elif kind == EffectType.CHORUS:
            filters.append(
                f"chorus=in_gain=0.7:out_gain=0.9:delays=20:decays=0.4:"
                f"speeds={_fmt(_params(node, 'rate_hz', 1.5))}:depths={_fmt(_params(node, 'depth_ms', 2.5))}"
            )
        elif kind == EffectType.FLANGER:
            filters.append(
                f"flanger=delay=2:depth={_fmt(_params(node, 'depth_ms', 2.0))}:regen=0:width=71:"
                f"speed={_fmt(_params(node, 'rate_hz', 0.5))}"
            )
        elif kind == EffectType.RING_MOD:
            # FFmpeg's tremolo is the safe single-input ring-mod-like effect.
            filters.append(
                f"tremolo=f={_fmt(_params(node, 'frequency_hz', 30.0))}:d={_fmt(_params(node, 'depth', 0.8))}"
            )
        elif kind == EffectType.TREMOLO:
            filters.append(
                f"tremolo=f={_fmt(_params(node, 'frequency_hz', 5.0))}:d={_fmt(_params(node, 'depth', 0.5))}"
            )
        elif kind == EffectType.TELEPHONE:
            filters.append("highpass=f=300,lowpass=f=3400")
        elif kind == EffectType.RADIO:
            filters.append("highpass=f=180,lowpass=f=5000,volume=1.5")
        elif kind == EffectType.WHISPER:
            filters.append(
                f"highpass=f=1200,lowpass=f=8000,volume={_fmt(0.5 + 0.5 * float(_params(node, 'intensity', 0.7)))}"
            )
        elif kind == EffectType.DISTORTION:
            filters.append(f"acrusher=bits=4:mode=log,volume={_fmt(_params(node, 'mix', 0.5))}")
        elif kind == EffectType.BITCRUSH:
            filters.append(f"acrusher=bits={_fmt(_params(node, 'bits', 4.0))}:mode=log")
        elif kind == EffectType.NOISE_GATE:
            filters.append(
                f"agate=threshold={_fmt(_params(node, 'threshold_db', -40.0))}dB:ratio={_fmt(_params(node, 'ratio', 8.0))}:attack={_fmt(_params(node, 'attack_ms', 5.0))}:release={_fmt(_params(node, 'release_ms', 100.0))}"
            )
        elif kind == EffectType.COMPRESSOR:
            filters.append(
                f"acompressor=threshold={_fmt(_params(node, 'threshold_db', -18.0))}dB:ratio={_fmt(_params(node, 'ratio', 4.0))}:attack={_fmt(_params(node, 'attack_ms', 10.0))}:release={_fmt(_params(node, 'release_ms', 100.0))}:makeup={10 ** (float(_params(node, 'makeup_db', 0.0)) / 20):.6f}"
            )
        elif kind == EffectType.NORMALIZE:
            filters.append(
                f"loudnorm=I={_fmt(_params(node, 'target_lufs', -16.0))}:TP={_fmt(_params(node, 'true_peak', -1.5))}:LRA=11"
            )
    return ",".join(filters)


def compile_visual_chain(chain: VisualEffectChain) -> str:
    """Compile visual effects to an FFmpeg ``-vf`` filtergraph."""
    validate_visual_chain(chain)
    filters: list[str] = []
    for node in chain.nodes:
        kind = node.kind
        p = node.parameters
        if kind == VisualEffectType.FADE:
            filters.append(
                f"fade=t=in:st={_fmt(p.get('start', 0.0))}:d={_fmt(p.get('duration', 1.0))}"
            )
        elif kind == VisualEffectType.SHAKE:
            amplitude = float(p.get("amplitude", 10.0))
            frequency = float(p.get("frequency", 5.0))
            filters.append(f"rotate=a='0.0001*{_fmt(amplitude)}*sin(n*{_fmt(frequency)})':c=none")
        elif kind == VisualEffectType.ZOOM:
            amount = float(p.get("amount", 0.2))
            duration = max(0.1, float(p.get("duration", 2.0)))
            filters.append(
                f"zoompan=z='min(zoom+{_fmt(amount / duration * 0.01)},1+{_fmt(amount)})':d=1:s=hd"
            )
        elif kind == VisualEffectType.COLOR_GRADE:
            filters.append(
                f"eq=saturation={_fmt(p.get('saturation', 1.0))}:contrast={_fmt(p.get('contrast', 1.0))}:brightness={_fmt(p.get('brightness', 0.0))}"
            )
        elif kind == VisualEffectType.VIGNETTE:
            filters.append(f"vignette=angle={_fmt(p.get('angle', 45.0))}")
        elif kind == VisualEffectType.SPEED_RAMP:
            filters.append(f"setpts=PTS/{_fmt(p.get('factor', 2.0))}")
    return ",".join(filters)
