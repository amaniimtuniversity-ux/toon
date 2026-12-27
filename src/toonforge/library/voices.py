"""Voice audition workflow and consent-checked profile creation."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from toonforge.config.schema import ProviderPreference
from toonforge.core.errors import NotFoundError, ValidationError
from toonforge.core.ids import new_id
from toonforge.core.models import Capability, VoiceCandidate, VoiceDesign, VoiceProfile
from toonforge.library.recommender import VoiceRecommender
from toonforge.library.repository import LibraryRepository, snapshot
from toonforge.providers.base import VoiceDesigner
from toonforge.providers.registry import ProviderRegistry
from toonforge.providers.resolver import ProviderResolver
from toonforge.storage.atomic import atomic_write_json


class VoiceService:
    """Coordinate recommendations, rejection history, auditions, and linking."""

    def __init__(self, repository: LibraryRepository) -> None:
        self.repository = repository
        self.recommender = VoiceRecommender()

    def _candidate_path(self, user_id: str, series_id: str, candidate_id: str) -> Path:
        self.repository.workspace._validate_id(candidate_id, "voice candidate")
        return (
            self.repository.workspace.series_dir(user_id, series_id)
            / "voices"
            / "candidates"
            / f"{candidate_id}.json"
        )

    def _save_candidate(self, user_id: str, candidate: VoiceCandidate) -> VoiceCandidate:
        atomic_write_json(
            self._candidate_path(user_id, candidate.series_id, candidate.id), snapshot(candidate)
        )
        return candidate

    def _get_candidate(
        self, user_id: str, series_reference: str, candidate_id: str
    ) -> VoiceCandidate:
        series = self.repository.get_series(user_id, series_reference)
        candidate = VoiceCandidate.model_validate(
            __import__("json").loads(
                self._candidate_path(user_id, series.id, candidate_id).read_text(encoding="utf-8")
            )
        )
        if candidate.series_id != series.id:
            raise NotFoundError("Voice candidate not found")
        return candidate

    def list_candidates(self, user_id: str, series_reference: str) -> list[VoiceCandidate]:
        "Return candidates."
        series = self.repository.get_series(user_id, series_reference)
        root = self.repository.workspace.series_dir(user_id, series.id) / "voices" / "candidates"
        if not root.exists():
            return []
        import json

        return [
            VoiceCandidate.model_validate(json.loads(path.read_text(encoding="utf-8")))
            for path in sorted(root.glob("*.json"))
        ]

    def suggest(
        self,
        user_id: str,
        series_reference: str,
        character_id: str,
        available: Iterable[VoiceDesign],
        count: int = 3,
    ) -> list[VoiceCandidate]:
        "Perform the suggest operation."
        series = self.repository.get_series(user_id, series_reference)
        character = self.repository.get_character(user_id, series.id, character_id)
        rejected = {
            c.design.voice_id
            for c in self.list_candidates(user_id, series.id)
            if c.status == "rejected"
        }
        suggestions = self.recommender.recommend(
            character, available, count=count, rejected_voice_ids=rejected
        )
        candidates: list[VoiceCandidate] = []
        for suggestion in suggestions:
            candidate = VoiceCandidate(
                id=new_id("voicecandidate"),
                series_id=series.id,
                character_id=character.id,
                design=suggestion.design,
                score=suggestion.score,
                explanation=suggestion.explanation,
            )
            candidates.append(self._save_candidate(user_id, candidate))
        return candidates

    def suggest_from_providers(
        self,
        user_id: str,
        series_reference: str,
        character_id: str,
        registry: ProviderRegistry,
        resolver: ProviderResolver,
        *,
        count: int = 3,
        preferences: Iterable[ProviderPreference] | None = None,
    ) -> list[VoiceCandidate]:
        """Rank voices from the first feasible catalog, with explicit fallback."""
        resolution = resolver.resolve(Capability.VOICE_CATALOG, preferences=preferences)
        if not resolution.chain:
            raise ValidationError(f"No feasible voice catalog provider: {resolution.explanation}")
        for spec in resolution.chain:
            try:
                catalog = registry.get(spec.name)
                designs = catalog.list_voices()
                normalized = [
                    design.model_copy(update={"provider": spec.name, "model": spec.version})
                    for design in designs
                ]
                candidates = self.suggest(
                    user_id, series_reference, character_id, normalized, count=count
                )
                for candidate in candidates:
                    candidate.explanation = (
                        f"{candidate.explanation}; provider {spec.name} is feasible; "
                        f"fallback order: {', '.join(item.name for item in resolution.chain)}"
                    )
                    self._save_candidate(user_id, candidate)
                return candidates
            except Exception:
                # A broken provider must not prevent a feasible fallback catalog.
                continue
        raise ValidationError("All feasible voice catalog providers failed")

    def design(
        self,
        user_id: str,
        series_reference: str,
        character_id: str,
        prompt: str,
        designer: VoiceDesigner,
        count: int = 3,
    ) -> list[VoiceCandidate]:
        "Perform the design operation."
        if not prompt.strip():
            raise ValidationError("Voice design prompt cannot be empty")
        series = self.repository.get_series(user_id, series_reference)
        character = self.repository.get_character(user_id, series.id, character_id)
        designs = designer.design(prompt, languages=character.languages, count=count)
        candidates = [
            self._save_candidate(
                user_id,
                VoiceCandidate(
                    id=new_id("voicecandidate"),
                    series_id=series.id,
                    character_id=character.id,
                    design=design,
                    score=100.0 - index,
                    explanation="User-requested voice design",
                ),
            )
            for index, design in enumerate(designs)
        ]
        return candidates

    def reject(
        self,
        user_id: str,
        series_reference: str,
        candidate_id: str,
        reason: str = "Rejected by user",
    ) -> VoiceCandidate:
        "Perform the reject operation."
        candidate = self._get_candidate(user_id, series_reference, candidate_id)
        if candidate.status == "chosen":
            raise ValidationError("A chosen candidate cannot be rejected")
        candidate.status = "rejected"
        candidate.rejection_reason = reason
        return self._save_candidate(user_id, candidate)

    def choose(
        self,
        user_id: str,
        series_reference: str,
        candidate_id: str,
        *,
        default_effect_chain_id: str | None = None,
    ) -> VoiceProfile:
        "Perform the choose operation."
        series = self.repository.get_series(user_id, series_reference)
        candidate = self._get_candidate(user_id, series_reference, candidate_id)
        if candidate.status != "pending":
            raise ValidationError("Only a pending candidate can be chosen")
        design = candidate.design
        preset_value = default_effect_chain_id or design.parameters.get("default_effect_chain_id")
        if preset_value is not None and not isinstance(preset_value, str):
            raise ValidationError("Default effect chain must be a preset ID")
        preset_id = preset_value or None
        if preset_id:
            self.repository.get_preset(user_id, series.id, preset_id)
        profile = VoiceProfile(
            id=new_id("voice"),
            series_id=series.id,
            character_id=candidate.character_id,
            name=design.name,
            languages=design.languages or ["en"],
            gender=design.gender,
            age=design.age,
            voice_prompt=design.description,
            provider=design.provider,
            model=design.model,
            voice_id=design.voice_id,
            parameters=design.parameters,
            sample_audio_id=(
                Path(design.sample_audio_path).stem if design.sample_audio_path else None
            ),
            default_effect_chain_id=preset_id,
            cloned=False,
            consent_flag=False,
        )
        self.repository.add_voice_profile(user_id, series.id, profile)
        self.repository.update_character(
            user_id,
            series.id,
            candidate.character_id,
            {"voice_profile_id": profile.id},
            changelog=f"Linked voice profile {profile.name}",
        )
        candidate.status = "chosen"
        self._save_candidate(user_id, candidate)
        return profile

    def create_cloned_profile(
        self, user_id: str, series_reference: str, profile: VoiceProfile
    ) -> VoiceProfile:
        """Persist a cloned profile only when explicit consent fields exist."""
        if profile.cloned and (not profile.consent_flag or not profile.consent_note):
            raise ValidationError("Cloned voice requires explicit consent and a consent note")
        return self.repository.add_voice_profile(user_id, series_reference, profile)
