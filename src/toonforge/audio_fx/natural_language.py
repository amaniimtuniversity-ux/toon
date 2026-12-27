"""Validate natural-language effect requests before using them."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from toonforge.audio_fx.validator import parse_chain
from toonforge.core.models import EffectChain, EffectType, ResolvedContext


class TextGeneratorProtocol(Protocol):
    "Public contract for TextGeneratorProtocol."

    def generate_text(
        self,
        prompt: str,
        schema: Mapping[str, Any],
        *,
        context: ResolvedContext | None = None,
        seed: int | None = None,
    ) -> dict[str, Any]:
        """Return schema-valid structured text from the generator."""
        ...


def effect_chain_schema() -> dict[str, Any]:
    "Perform the effect chain schema operation."
    return {
        "title": "effect-chain",
        "type": "object",
        "properties": {
            "nodes": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "properties": {
                        "kind": {"type": "string", "enum": [item.value for item in EffectType]},
                        "parameters": {"type": "object"},
                    },
                    "required": ["kind", "parameters"],
                },
            }
        },
        "required": ["nodes"],
        "additionalProperties": False,
    }


def chain_from_natural_language(generator: TextGeneratorProtocol, request: str) -> EffectChain:
    """Route an LLM request through a schema and strict validation/clamping."""
    if not request.strip():
        raise ValueError("Effect request cannot be empty")
    output = generator.generate_text(request, effect_chain_schema())
    # Clamp numeric values produced by an LLM; unknown kinds/keys are rejected.
    return parse_chain(output, clamp=True)
