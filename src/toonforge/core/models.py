"""Validated, JSON-serializable domain models.

The models in this module deliberately contain no I/O.  They are the contract
shared by repositories, providers, job stages, and the future web UI.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def utcnow() -> datetime:
    "Perform the utcnow operation."
    return datetime.now(timezone.utc)


class DomainModel(BaseModel):
    """Base model with strict unknown-field handling and schema versioning."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)
    schema_version: int = Field(default=1, ge=1)


class ProviderKind(str, Enum):
    "Pydantic domain contract for ProviderKind."

    API = "api"
    LOCAL = "local"
    MOCK = "mock"


class Capability(str, Enum):
    "Pydantic domain contract for Capability."

    TEXT = "text"
    TTS = "tts"
    VOICE_DESIGN = "voice_design"
    VOICE_CATALOG = "voice_catalog"
    IMAGE = "image"
    VIDEO = "video"
    MUSIC = "music"
    SFX = "sfx"
    TRANSCRIBE = "transcribe"
    ALIGN = "align"
    EMBED = "embed"


class CostTier(str, Enum):
    "Pydantic domain contract for CostTier."

    FREE = "free"
    FREEMIUM = "freemium"
    PAID = "paid"


class QualityTier(str, Enum):
    "Pydantic domain contract for QualityTier."

    DRAFT = "draft"
    STANDARD = "standard"
    HIGH = "high"


class HardwareProfileName(str, Enum):
    "Pydantic domain contract for HardwareProfileName."

    LITE = "LITE"
    STANDARD = "STANDARD"
    GPU_12GB = "GPU_12GB"
    GPU_16GB = "GPU_16GB"
    MULTI_GPU = "MULTI_GPU"


class Role(str, Enum):
    "Pydantic domain contract for Role."

    OWNER = "owner"
    MEMBER = "member"


class ProjectPermission(str, Enum):
    "Pydantic domain contract for ProjectPermission."

    VIEWER = "viewer"
    EDITOR = "editor"
    OWNER = "owner"


class LicenseDecisionName(str, Enum):
    "Pydantic domain contract for LicenseDecisionName."

    ALLOW = "allow"
    WARN = "warn"
    BLOCK = "block"


class LicenseCategory(str, Enum):
    "Pydantic domain contract for LicenseCategory."

    PUBLIC_DOMAIN = "Public Domain"
    CC0 = "CC0"
    CC_BY = "CC BY"
    CC_BY_SA = "CC BY-SA"
    CC_BY_NC = "CC BY-NC"
    CC_BY_ND = "CC BY-ND"
    CC_BY_NC_ND = "CC BY-NC-ND"
    APACHE_2_0 = "Apache-2.0"
    MIT = "MIT"
    OPEN_RAIL = "OpenRAIL"
    OPEN_RAIL_M = "OpenRAIL-M"
    OPEN_RAIL_COM_PLUS = "OpenRAIL-Com+"
    CUSTOM_NONCOMMERCIAL = "custom/non-commercial"
    UNKNOWN = "unknown"


class User(DomainModel):
    "Pydantic domain contract for User."

    id: str
    userid_normalized: str
    userid_display: str
    password_hash: str = Field(repr=False)
    is_solo: bool = False
    disabled: bool = False
    failed_login_count: int = Field(default=0, ge=0)
    locked_until: datetime | None = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Session(DomainModel):
    "Pydantic domain contract for Session."

    id: str
    user_id: str
    token_hash: str = Field(repr=False)
    expires_at: datetime
    created_at: datetime = Field(default_factory=utcnow)
    last_seen_at: datetime | None = None
    revoked_at: datetime | None = None


class ProjectMember(DomainModel):
    "Pydantic domain contract for ProjectMember."

    project_id: str
    user_id: str
    role: Role = Role.MEMBER
    permission: ProjectPermission = ProjectPermission.EDITOR
    created_at: datetime = Field(default_factory=utcnow)


class StyleGuide(DomainModel):
    "Pydantic domain contract for StyleGuide."

    visual_style: str = "colorful 2D cartoon"
    color_palette: list[str] = Field(default_factory=list)
    recurring_rules: list[str] = Field(default_factory=list)
    forbidden_content: list[str] = Field(default_factory=list)
    aspect_ratio: str = "16:9"


class SeriesBible(DomainModel):
    "Pydantic domain contract for SeriesBible."

    title: str = Field(min_length=1, max_length=200)
    logline: str = ""
    genre: str = "family adventure"
    target_audience: str = "all ages"
    default_languages: list[str] = Field(default_factory=lambda: ["en"])
    tone: str = "warm"
    style_guide: StyleGuide = Field(default_factory=StyleGuide)
    content_rating: str = "G"
    recurring_rules: list[str] = Field(default_factory=list)


class Series(DomainModel):
    "Pydantic domain contract for Series."

    id: str
    user_id: str
    name: str = Field(min_length=1, max_length=200)
    normalized_name: str
    bible: SeriesBible
    current_version: int = Field(default=1, ge=1)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class SeriesVersion(DomainModel):
    "Pydantic domain contract for SeriesVersion."

    series_id: str
    version: int = Field(ge=1)
    changelog: str
    snapshot: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utcnow)


class CharacterConsistency(DomainModel):
    "Pydantic domain contract for CharacterConsistency."

    seed: int | None = None
    embeddings_slot: str | None = None
    lora_ip_adapter_slot: str | None = None
    color_palette: list[str] = Field(default_factory=list)
    reference_asset_ids: list[str] = Field(default_factory=list)


class Character(DomainModel):
    "Pydantic domain contract for Character."

    id: str
    series_id: str
    name: str = Field(min_length=1, max_length=100)
    normalized_name: str
    aliases: list[str] = Field(default_factory=list)
    role: str = "supporting"
    age_group: str = "adult"
    gender: str = "unspecified"
    languages: list[str] = Field(default_factory=lambda: ["en"])
    personality_traits: list[str] = Field(default_factory=list)
    catchphrases: list[str] = Field(default_factory=list)
    visual_description: str = ""
    reference_images: list[str] = Field(default_factory=list)
    consistency: CharacterConsistency = Field(default_factory=CharacterConsistency)
    default_outfits: list[str] = Field(default_factory=list)
    voice_profile_id: str | None = None
    current_version: int = Field(default=1, ge=1)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    @field_validator("aliases")
    @classmethod
    def unique_aliases(cls, value: list[str]) -> list[str]:
        "Perform the unique aliases operation."
        return list(dict.fromkeys(value))


class CharacterVersion(DomainModel):
    "Pydantic domain contract for CharacterVersion."

    character_id: str
    version: int = Field(ge=1)
    changelog: str
    snapshot: dict[str, Any]
    created_at: datetime = Field(default_factory=utcnow)


class Location(DomainModel):
    "Pydantic domain contract for Location."

    id: str
    series_id: str
    name: str
    normalized_name: str
    aliases: list[str] = Field(default_factory=list)
    description: str = ""
    references: list[str] = Field(default_factory=list)
    current_version: int = Field(default=1, ge=1)


class Prop(DomainModel):
    "Pydantic domain contract for Prop."

    id: str
    series_id: str
    name: str
    normalized_name: str
    aliases: list[str] = Field(default_factory=list)
    description: str = ""
    references: list[str] = Field(default_factory=list)
    current_version: int = Field(default=1, ge=1)


class LocationVersion(DomainModel):
    """Immutable snapshot of a location definition."""

    location_id: str
    version: int = Field(ge=1)
    changelog: str
    snapshot: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utcnow)


class PropVersion(DomainModel):
    """Immutable snapshot of a prop definition."""

    prop_id: str
    version: int = Field(ge=1)
    changelog: str
    snapshot: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utcnow)


class LicenseRecord(DomainModel):
    "Pydantic domain contract for LicenseRecord."

    identifier: str = LicenseCategory.UNKNOWN.value
    name: str = "Unknown"
    commercial_ok: bool = False
    attribution_required: bool = False
    share_alike: bool = False
    verification: Literal["verified", "verify"] = "verify"
    url: str | None = None
    notes: str = ""


class ProvenanceRecord(DomainModel):
    "Pydantic domain contract for ProvenanceRecord."

    provider: str
    model: str
    model_version: str = "unknown"
    prompt: str = ""
    seed: int | None = None
    license: LicenseRecord = Field(default_factory=LicenseRecord)
    timestamp: datetime = Field(default_factory=utcnow)
    source: str = "generated"
    parameters: dict[str, Any] = Field(default_factory=dict)


class Asset(DomainModel):
    "Pydantic domain contract for Asset."

    id: str
    user_id: str
    series_id: str | None = None
    kind: str = "image"
    name: str = ""
    library: Literal["sfx", "music"] | None = None
    path: str
    sha256: str
    media_type: str = "application/octet-stream"
    provenance: ProvenanceRecord
    license: LicenseRecord | None = None
    created_at: datetime = Field(default_factory=utcnow)


class EffectType(str, Enum):
    "Pydantic domain contract for EffectType."

    PITCH_SHIFT = "pitch_shift"
    TEMPO = "tempo"
    VOLUME = "volume"
    LOW_PASS = "low_pass"
    HIGH_PASS = "high_pass"
    EQ = "eq"
    ECHO = "echo"
    REVERB = "reverb"
    CHORUS = "chorus"
    FLANGER = "flanger"
    RING_MOD = "ring_mod"
    TREMOLO = "tremolo"
    TELEPHONE = "telephone"
    RADIO = "radio"
    WHISPER = "whisper"
    DISTORTION = "distortion"
    BITCRUSH = "bitcrush"
    NOISE_GATE = "noise_gate"
    COMPRESSOR = "compressor"
    NORMALIZE = "normalize"


class EffectNode(DomainModel):
    "Pydantic domain contract for EffectNode."

    kind: EffectType
    parameters: dict[str, float | int | bool | str] = Field(default_factory=dict)


class EffectChain(DomainModel):
    "Pydantic domain contract for EffectChain."

    nodes: list[EffectNode] = Field(default_factory=list)


class EffectPreset(DomainModel):
    "Pydantic domain contract for EffectPreset."

    id: str
    series_id: str
    name: str
    description: str = ""
    chain: EffectChain
    is_builtin: bool = False
    current_version: int = Field(default=1, ge=1)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class EffectPresetVersion(DomainModel):
    "Pydantic domain contract for EffectPresetVersion."

    preset_id: str
    version: int = Field(ge=1)
    changelog: str
    snapshot: dict[str, Any]
    created_at: datetime = Field(default_factory=utcnow)


class VoiceProfile(DomainModel):
    "Pydantic domain contract for VoiceProfile."

    id: str
    series_id: str
    character_id: str | None = None
    name: str
    languages: list[str] = Field(default_factory=lambda: ["en"])
    gender: str = "unspecified"
    age: str = "adult"
    voice_prompt: str = ""
    provider: str = "mock"
    model: str = "mock-tts-v1"
    voice_id: str = "mock-voice"
    parameters: dict[str, Any] = Field(default_factory=dict)
    reference_audio_id: str | None = None
    cloned: bool = False
    consent_flag: bool = False
    consent_note: str | None = None
    seed: int | None = None
    default_effect_chain_id: str | None = None
    sample_audio_id: str | None = None
    current_version: int = Field(default=1, ge=1)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    @model_validator(mode="after")
    def validate_cloning_consent(self) -> VoiceProfile:
        """A cloned voice must have an explicit consent record."""
        if self.cloned and (not self.consent_flag or not self.consent_note):
            raise ValueError("cloned voices require consent_flag and a consent_note")
        return self


class VoiceProfileVersion(DomainModel):
    "Pydantic domain contract for VoiceProfileVersion."

    profile_id: str
    version: int = Field(ge=1)
    changelog: str
    snapshot: dict[str, Any]
    created_at: datetime = Field(default_factory=utcnow)


class VoiceDesign(DomainModel):
    "Pydantic domain contract for VoiceDesign."

    name: str
    provider: str = "mock"
    model: str = "mock-voice-design-v1"
    voice_id: str
    languages: list[str] = Field(default_factory=list)
    gender: str = "unspecified"
    age: str = "adult"
    description: str = ""
    parameters: dict[str, Any] = Field(default_factory=dict)
    sample_audio_path: str | None = None


class VoiceCandidate(DomainModel):
    "Pydantic domain contract for VoiceCandidate."

    id: str
    series_id: str
    character_id: str
    design: VoiceDesign
    score: float = 0.0
    explanation: str = ""
    status: Literal["pending", "chosen", "rejected"] = "pending"
    rejection_reason: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class DialogueLine(DomainModel):
    "Pydantic domain contract for DialogueLine."

    speaker: str
    text: str
    language: str = "en"
    start_seconds: float | None = Field(default=None, ge=0)
    end_seconds: float | None = Field(default=None, ge=0)


class Shot(DomainModel):
    "Pydantic domain contract for Shot."

    id: str
    scene_id: str
    index: int = Field(ge=0)
    camera: str = "medium shot"
    duration: float = Field(default=4.0, gt=0, le=120)
    characters_present: list[str] = Field(default_factory=list)
    dialogue: list[DialogueLine] = Field(default_factory=list)
    action: str = ""
    background: str = ""
    mood: str = "neutral"


class Scene(DomainModel):
    "Pydantic domain contract for Scene."

    id: str
    episode_id: str
    index: int = Field(ge=0)
    name: str = "Scene"
    description: str = ""
    shots: list[Shot] = Field(default_factory=list)


class ContinuityEntry(DomainModel):
    "Pydantic domain contract for ContinuityEntry."

    id: str
    series_id: str
    episode_id: str | None = None
    summary: str
    events: list[str] = Field(default_factory=list)
    relationships: dict[str, str] = Field(default_factory=dict)
    running_gags: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)


class ResolvedContext(DomainModel):
    "Pydantic domain contract for ResolvedContext."

    series_id: str
    series_name: str
    bible: SeriesBible
    characters: list[Character] = Field(default_factory=list)
    locations: list[Location] = Field(default_factory=list)
    props: list[Prop] = Field(default_factory=list)
    voices: list[VoiceProfile] = Field(default_factory=list)
    presets: list[EffectPreset] = Field(default_factory=list)
    continuity: list[ContinuityEntry] = Field(default_factory=list)
    pinned_versions: dict[str, int] = Field(default_factory=dict)


class Episode(DomainModel):
    "Pydantic domain contract for Episode."

    id: str
    user_id: str
    series_id: str
    name: str
    prompt: str
    status: Literal["draft", "running", "paused", "completed", "failed", "cancelled"] = "draft"
    resolved_context: ResolvedContext
    entity_versions: dict[str, int] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    completed_at: datetime | None = None


class ProviderResources(DomainModel):
    "Pydantic domain contract for ProviderResources."

    vram_gb: float = Field(default=0, ge=0)
    ram_gb: float = Field(default=0, ge=0)
    disk_gb: float = Field(default=0, ge=0)
    needs_internet: bool = False
    needs_gpu: bool = False


class RateLimitSpec(DomainModel):
    "Pydantic domain contract for RateLimitSpec."

    requests_per_minute: float = Field(default=60, gt=0)
    burst: int = Field(default=10, ge=1)


class ProviderSpec(DomainModel):
    "Pydantic domain contract for ProviderSpec."

    name: str
    display_name: str = ""
    capabilities: list[Capability]
    kind: ProviderKind = ProviderKind.MOCK
    version: str = "1"
    resources: ProviderResources = Field(default_factory=ProviderResources)
    license: LicenseRecord = Field(default_factory=LicenseRecord)
    rate_limit: RateLimitSpec = Field(default_factory=RateLimitSpec)
    quality_tier: QualityTier = QualityTier.STANDARD
    cost_tier: CostTier = CostTier.FREE
    supported_languages: list[str] = Field(default_factory=list)
    requires_api_key: bool = False
    commercial_ok: bool = True
    verify_license: bool = False


class ProviderCall(DomainModel):
    "Pydantic domain contract for ProviderCall."

    id: str
    capability: Capability
    provider: str
    model: str
    user_id: str | None = None
    status: Literal["started", "succeeded", "failed", "fallback"] = "started"
    started_at: datetime = Field(default_factory=utcnow)
    finished_at: datetime | None = None
    duration_ms: float | None = None
    error: str | None = None
    input_hash: str | None = None
    output_ref: str | None = None
    asset_id: str | None = None
    idempotency_key: str | None = None
    attempt: int = 1
    fallback_from: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class StageResult(DomainModel):
    "Pydantic domain contract for StageResult."

    job_id: str
    stage: str
    status: Literal["pending", "running", "succeeded", "failed", "skipped", "cancelled"] = "pending"
    item_index: int | None = None
    input_hash: str | None = None
    output_hash: str | None = None
    output_ref: str | None = None
    error: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Job(DomainModel):
    "Pydantic domain contract for Job."

    id: str
    user_id: str
    series_id: str
    episode_id: str
    pipeline: str = "mock-episode-v1"
    status: Literal["pending", "running", "paused", "completed", "failed", "cancelled"] = "pending"
    current_stage: str | None = None
    inputs: dict[str, Any] = Field(default_factory=dict)
    outputs: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    cancellation_requested: bool = False
    time_budget_seconds: int | None = None


class VisualEffectType(str, Enum):
    "Pydantic domain contract for VisualEffectType."

    FADE = "fade"
    SHAKE = "shake"
    ZOOM = "zoom"
    COLOR_GRADE = "color_grade"
    VIGNETTE = "vignette"
    SPEED_RAMP = "speed_ramp"


class VisualEffectNode(DomainModel):
    "Pydantic domain contract for VisualEffectNode."

    kind: VisualEffectType
    parameters: dict[str, float | int | bool | str] = Field(default_factory=dict)


class VisualEffectChain(DomainModel):
    "Pydantic domain contract for VisualEffectChain."

    nodes: list[VisualEffectNode] = Field(default_factory=list)


class TranscriptSegment(DomainModel):
    "Pydantic domain contract for TranscriptSegment."

    start: float = Field(ge=0)
    end: float = Field(ge=0)
    text: str


class AlignmentSegment(DomainModel):
    "Pydantic domain contract for AlignmentSegment."

    speaker: str
    text: str
    start: float = Field(ge=0)
    end: float = Field(ge=0)
