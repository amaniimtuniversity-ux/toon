"""Deterministic metadata-based voice recommendation."""

from __future__ import annotations

from collections.abc import Iterable

from pydantic import BaseModel

from toonforge.core.models import Character, VoiceDesign


class VoiceSuggestion(BaseModel):
    "Public contract for VoiceSuggestion."

    design: VoiceDesign
    score: float
    explanation: str
    rank: int


class VoiceRecommender:
    """Rank voices by explicit metadata, with deterministic tie breaking.

    This is intentionally not an LLM: the same character and catalog always
    produce the same order, which makes audition history and tests reproducible.
    """

    def __init__(self) -> None:
        self._personality_terms = {
            "cheerful": ("cheerful", "bright", "happy", "upbeat"),
            "happy": ("cheerful", "bright", "happy", "upbeat"),
            "grumpy": ("grumpy", "deep", "low", "slow"),
            "angry": ("angry", "deep", "harsh", "loud"),
            "shy": ("soft", "quiet", "young", "gentle"),
            "old": ("old", "deep", "slow", "warm"),
            "robot": ("robot", "mechanical", "synthetic"),
            "child": ("child", "young", "high", "bright"),
        }

    def recommend(
        self,
        character: Character,
        available: Iterable[VoiceDesign],
        *,
        count: int = 3,
        rejected_voice_ids: set[str] | None = None,
    ) -> list[VoiceSuggestion]:
        "Perform the recommend operation."
        if count < 1:
            return []
        rejected = rejected_voice_ids or set()
        scored: list[tuple[float, str, VoiceDesign, list[str]]] = []
        for design in available:
            if design.voice_id in rejected:
                continue
            score = 0.0
            reasons: list[str] = []
            if design.languages and character.languages:
                if set(design.languages) & set(character.languages):
                    score += 30
                    reasons.append("language matches")
                else:
                    score -= 15
            if design.gender != "unspecified" and character.gender != "unspecified":
                if design.gender == character.gender:
                    score += 25
                    reasons.append("gender descriptor matches")
                else:
                    score -= 8
            if design.age == character.age_group:
                score += 20
                reasons.append("age descriptor matches")
            elif design.age != "adult" and character.age_group != "adult":
                score -= 5
            text = " ".join(
                [
                    design.description,
                    design.name,
                    design.voice_id,
                    " ".join(
                        design.parameters.get("tags", [])
                        if isinstance(design.parameters.get("tags"), list)
                        else []
                    ),
                ]
            ).casefold()
            for trait in character.personality_traits:
                terms = self._personality_terms.get(trait.casefold(), (trait.casefold(),))
                if any(term in text for term in terms):
                    score += 18
                    reasons.append(f"personality term matches: {trait}")
            if character.visual_description:
                visual = character.visual_description.casefold()
                if any(
                    word in text for word in ("deep", "high", "soft", "robot") if word in visual
                ):
                    score += 8
                    reasons.append("visual description informs timbre")
            # Stable baseline makes metadata-poor catalogs still rank sensibly.
            score += 50
            scored.append((score, design.voice_id, design, reasons))
        scored.sort(key=lambda item: (-item[0], item[1]))
        suggestions: list[VoiceSuggestion] = []
        for rank, (score, _, design, reasons) in enumerate(scored[:count], start=1):
            explanation = (
                "; ".join(reasons) if reasons else "metadata baseline; no strong personality match"
            )
            suggestions.append(
                VoiceSuggestion(
                    design=design, score=round(score, 3), explanation=explanation, rank=rank
                )
            )
        return suggestions
