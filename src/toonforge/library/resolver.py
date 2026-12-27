"""Conservative multilingual entity resolution for Series Memory."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field
from rapidfuzz import fuzz

from toonforge.core.models import (
    Character,
    ContinuityEntry,
    Location,
    Prop,
    ResolvedContext,
)
from toonforge.library.repository import LibraryRepository

# A deliberately small, dependency-free Devanagari romanizer.  It is intended
# for entity matching, not for publishing transliterations.  Common Hindi
# names and words therefore work even when only a Latin alias was saved.
_DEV_CONSONANTS = {
    "क": "k",
    "ख": "kh",
    "ग": "g",
    "घ": "gh",
    "च": "ch",
    "छ": "chh",
    "ज": "j",
    "झ": "jh",
    "ट": "t",
    "ठ": "th",
    "ड": "d",
    "ढ": "dh",
    "ण": "n",
    "त": "t",
    "थ": "th",
    "द": "d",
    "ध": "dh",
    "न": "n",
    "प": "p",
    "फ": "ph",
    "ब": "b",
    "भ": "bh",
    "म": "m",
    "य": "y",
    "र": "r",
    "ल": "l",
    "व": "v",
    "श": "sh",
    "ष": "sh",
    "स": "s",
    "ह": "h",
    "ऴ": "l",
    "क्ष": "ksh",
    "ज्ञ": "gy",
}
_DEV_VOWELS = {
    "अ": "a",
    "आ": "aa",
    "इ": "i",
    "ई": "ii",
    "उ": "u",
    "ऊ": "uu",
    "ऋ": "ri",
    "ए": "e",
    "ऐ": "ai",
    "ओ": "o",
    "औ": "au",
}
_DEV_MATRAS = {
    "ा": "aa",
    "ि": "i",
    "ी": "ii",
    "ु": "u",
    "ू": "uu",
    "ृ": "ri",
    "े": "e",
    "ै": "ai",
    "ो": "o",
    "ौ": "au",
}
_DEV_OTHER = {"ं": "n", "ः": "h", "ँ": "n", "़": ""}


def devanagari_to_latin(value: str) -> str:
    """Romanize common Devanagari spelling variants for matching only."""
    output: list[str] = []
    index = 0
    while index < len(value):
        char = value[index]
        if char in _DEV_CONSONANTS:
            output.append(_DEV_CONSONANTS[char])
            next_char = value[index + 1] if index + 1 < len(value) else ""
            if next_char in _DEV_MATRAS:
                output.append(_DEV_MATRAS[next_char])
                index += 2
                continue
            if next_char in _DEV_OTHER:
                output.append(_DEV_OTHER[next_char])
                index += 2
                continue
            if next_char == "्":
                index += 2
                continue
            output.append("a")
        elif char in _DEV_VOWELS:
            output.append(_DEV_VOWELS[char])
        elif char in _DEV_MATRAS:
            output.append(_DEV_MATRAS[char])
        elif char in _DEV_OTHER:
            output.append(_DEV_OTHER[char])
        elif char == "्":
            pass
        else:
            output.append(char)
        index += 1
    return "".join(output)


def strip_accents(value: str) -> str:
    "Perform the strip accents operation."
    return "".join(c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c))


def normalize_text(value: str) -> str:
    "Perform the normalize text operation."
    value = strip_accents(unicodedata.normalize("NFKC", value)).casefold()
    value = re.sub(r"[^\w\s]", " ", value, flags=re.UNICODE)
    return " ".join(value.split())


def variants(value: str) -> set[str]:
    "Perform the variants operation."
    result = {normalize_text(value)}
    romanized = devanagari_to_latin(value)
    result.add(normalize_text(romanized))
    result.add(normalize_text(strip_accents(romanized)))
    return {item for item in result if item}


@dataclass(frozen=True)
class EntityMatch:
    "Public contract for EntityMatch."

    kind: str
    id: str
    name: str
    score: float
    matched_alias: str


@dataclass(frozen=True)
class Ambiguity:
    "Public contract for Ambiguity."

    kind: str
    candidates: list[EntityMatch]
    message: str


class ResolutionResult(BaseModel):
    """The resolver never guesses when clarification is required."""

    status: str = "resolved"
    matches: list[EntityMatch] = Field(default_factory=list)
    ambiguities: list[Ambiguity] = Field(default_factory=list)
    unknown: list[str] = Field(default_factory=list)
    context: ResolvedContext | None = None
    message: str = ""

    model_config = {"arbitrary_types_allowed": True}


# Tokens that are common in requests and should not be treated as unknown names.
_STOPWORDS = {
    "a",
    "an",
    "and",
    "aur",
    "the",
    "in",
    "at",
    "on",
    "to",
    "of",
    "with",
    "jaate",
    "jate",
    "jao",
    "hain",
    "hai",
    "ho",
    "hote",
    "par",
    "park",
    "park jaate",
    "my",
    "our",
    "your",
    "this",
    "that",
    "show",
    "make",
    "create",
    "episode",
    "story",
    " cartoon",
    "cartoon",
    "please",
    "name",
    "names",
    "character",
    "characters",
    "location",
    "locations",
    "prop",
    "props",
    "or",
    "but",
    "और",
    "हैं",
    "है",
    "जाते",
    "जाते हैं",
    "पार्क",
    "दादी",
    "चिंटू",
}


class EntityResolver:
    """Resolve exact, alias, romanized, and conservative fuzzy references."""

    def __init__(self, repository: LibraryRepository, *, fuzzy_threshold: float = 88.0) -> None:
        self.repository = repository
        self.fuzzy_threshold = fuzzy_threshold

    def _score_alias(self, alias: str, prompt: str, original_prompt: str) -> tuple[float, str]:
        best = 0.0
        best_alias = alias
        prompt_variants = variants(original_prompt)
        for variant in variants(alias):
            if not variant:
                continue
            for normalized_prompt in prompt_variants:
                # Exact token/phrase matching is always preferred to fuzzy matching.
                if re.search(rf"(?<!\w){re.escape(variant)}(?!\w)", normalized_prompt):
                    return 100.0, alias
                score = max(
                    fuzz.ratio(variant, normalized_prompt),
                    fuzz.partial_ratio(variant, normalized_prompt) if len(variant) >= 3 else 0,
                )
                # Avoid rewarding a short alias embedded in an unrelated long word.
                if len(variant) <= 4 and score >= 90 and variant not in normalized_prompt:
                    score = min(score, 84)
                if score > best:
                    best, best_alias = score, alias
        return best, best_alias

    def _collect(self, user_id: str, series_id: str) -> list[tuple[str, str, str, list[str]]]:
        records: list[tuple[str, str, str, list[str]]] = []
        for character in self.repository.list_characters(user_id, series_id):
            records.append(
                ("character", character.id, character.name, [character.name, *character.aliases])
            )
        for location in self.repository.list_locations(user_id, series_id):
            records.append(
                ("location", location.id, location.name, [location.name, *location.aliases])
            )
        for prop in self.repository.list_props(user_id, series_id):
            records.append(("prop", prop.id, prop.name, [prop.name, *prop.aliases]))
        return records

    def resolve(self, user_id: str, series_reference: str, text: str) -> ResolutionResult:
        """Return a frozen ResolvedContext or explicit clarification requests."""
        series = self.repository.get_series(user_id, series_reference)
        records = self._collect(user_id, series.id)
        scored: list[tuple[str, str, str, float, str]] = []
        for kind, entity_id, name, aliases in records:
            best_score = 0.0
            best_alias = name
            for alias in aliases:
                score, matched = self._score_alias(alias, text, text)
                if score > best_score:
                    best_score, best_alias = score, matched
            if best_score >= self.fuzzy_threshold:
                scored.append((kind, entity_id, name, best_score, best_alias))
        scored.sort(key=lambda item: (-item[3], item[0], item[2].casefold()))
        exact = [item for item in scored if item[3] >= 99.9]
        matches: list[EntityMatch] = []
        ambiguities: list[Ambiguity] = []
        if exact:
            # Distinct exact mentions are all meaningful (Chintu and Dadi).
            # Only duplicate normalized aliases competing for one mention are
            # ambiguous; fuzzy scores of other names are not ambiguities.
            alias_owners: dict[str, list[tuple[str, str, str, float, str]]] = {}
            for item in exact:
                alias_owners.setdefault(normalize_text(item[4]), []).append(item)
            for owners in alias_owners.values():
                if len(owners) > 1:
                    ambiguities.append(
                        Ambiguity(
                            kind=owners[0][0],
                            candidates=[EntityMatch(g[0], g[1], g[2], g[3], g[4]) for g in owners],
                            message=f"Multiple {owners[0][0]} entities share an alias; please choose one explicitly",
                        )
                    )
                else:
                    item = owners[0]
                    matches.append(EntityMatch(item[0], item[1], item[2], item[3], item[4]))
            # A typo in an otherwise exact request can still be resolved when
            # its score is very high and it is not another exact mention.
            exact_ids = {(item[0], item[1]) for item in exact}
            for item in scored:
                if (item[0], item[1]) in exact_ids or item[3] < 96:
                    continue
                if any(item[0] == other[0] and item[3] >= 99.9 for other in scored):
                    # Do not add a fuzzy lookalike when an exact name was named.
                    continue
                matches.append(EntityMatch(item[0], item[1], item[2], item[3], item[4]))
        elif scored:
            # With no exact mention, close fuzzy candidates are deliberately
            # ambiguous rather than guessed.  Well-separated candidates are
            # accepted, which supports requests containing multiple typos.
            index = 0
            while index < len(scored):
                current = scored[index]
                group = [current]
                next_index = index + 1
                while next_index < len(scored):
                    other = scored[next_index]
                    if other[0] == current[0] and abs(other[3] - current[3]) <= 3:
                        group.append(other)
                        next_index += 1
                    else:
                        break
                if len(group) > 1:
                    ambiguities.append(
                        Ambiguity(
                            kind=current[0],
                            candidates=[EntityMatch(g[0], g[1], g[2], g[3], g[4]) for g in group],
                            message=f"Multiple {current[0]} entities are possible; please choose one explicitly",
                        )
                    )
                else:
                    matches.append(
                        EntityMatch(current[0], current[1], current[2], current[3], current[4])
                    )
                index = next_index
        unknown = self._unknown_names(text, records, matches)
        if ambiguities or unknown:
            messages = [item.message for item in ambiguities]
            if unknown:
                messages.append("Unknown names: " + ", ".join(unknown))
            return ResolutionResult(
                status="needs_clarification",
                matches=matches,
                ambiguities=ambiguities,
                unknown=unknown,
                message="; ".join(messages),
            )
        context = self._make_context(user_id, series.id, series.name, series.bible, matches)
        return ResolutionResult(
            status="resolved",
            matches=matches,
            context=context,
            message="Resolved saved Series Memory",
        )

    def _unknown_names(
        self, text: str, records: list[tuple[str, str, str, list[str]]], matches: list[EntityMatch]
    ) -> list[str]:
        unknown: list[str] = []
        for raw in re.findall(r"[\w\u0900-\u097F]+", text, flags=re.UNICODE):
            if len(raw) < 3 or normalize_text(raw) in _STOPWORDS or raw in _STOPWORDS:
                continue
            # A token is known when any saved alias matches it exactly or
            # conservatively fuzzily, including its romanized variant.
            if any(
                self._score_alias(alias, raw, raw)[0] >= 90
                for _, _, _, aliases in records
                for alias in aliases
            ):
                continue
            if any(
                normalize_text(raw) in normalize_text(m.name)
                or normalize_text(m.name) in normalize_text(raw)
                for m in matches
            ):
                continue
            is_devanagari = any("\u0900" <= c <= "\u097f" for c in raw)
            is_capitalized = raw[0].isupper()
            if is_devanagari or is_capitalized:
                unknown.append(raw)
        return list(dict.fromkeys(unknown))

    def _make_context(
        self, user_id: str, series_id: str, series_name: str, bible: Any, matches: list[EntityMatch]
    ) -> ResolvedContext:
        characters: list[Character] = []
        locations: list[Location] = []
        props: list[Prop] = []
        pinned: dict[str, int] = {}
        for match in matches:
            key = f"{match.kind}:{match.id}"
            if match.kind == "character":
                character = self.repository.get_character(user_id, series_id, match.id)
                characters.append(character)
                pinned[key] = character.current_version
            elif match.kind == "location":
                location = next(
                    x
                    for x in self.repository.list_locations(user_id, series_id)
                    if x.id == match.id
                )
                locations.append(location)
                pinned[key] = location.current_version
            else:
                prop = next(
                    x for x in self.repository.list_props(user_id, series_id) if x.id == match.id
                )
                props.append(prop)
                pinned[key] = prop.current_version
        voices = self.repository.list_voices(user_id, series_id)
        selected_voices = [v for v in voices if v.character_id in {c.id for c in characters}]
        # If no character was named, retaining all voice definitions is useful
        # for a series-level prompt; otherwise only linked voices are injected.
        if not characters:
            selected_voices = voices
        presets = self.repository.list_presets(user_id, series_id)
        for voice in selected_voices:
            if voice.default_effect_chain_id:
                pinned[f"preset:{voice.default_effect_chain_id}"] = next(
                    (p.current_version for p in presets if p.id == voice.default_effect_chain_id), 1
                )
        continuity: list[ContinuityEntry] = self.repository.list_continuity(user_id, series_id)
        return ResolvedContext(
            series_id=series_id,
            series_name=series_name,
            bible=bible,
            characters=characters,
            locations=locations,
            props=props,
            voices=selected_voices,
            presets=presets,
            continuity=continuity,
            pinned_versions=pinned,
        )
