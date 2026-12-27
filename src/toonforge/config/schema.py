"""Configuration schema with explicit validation errors."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from toonforge.core.models import Capability, HardwareProfileName


class ProviderPreference(BaseModel):
    "Public contract for ProviderPreference."

    model_config = ConfigDict(extra="forbid")
    provider: str
    enabled: bool = True


class JobsConfig(BaseModel):
    "Public contract for JobsConfig."

    model_config = ConfigDict(extra="forbid")
    default_time_budget_seconds: int | None = Field(default=None, gt=0)
    max_retries: int = Field(default=3, ge=0, le=20)
    retry_base_seconds: float = Field(default=0.25, gt=0)
    retry_max_seconds: float = Field(default=30, gt=0)


class LicensingConfig(BaseModel):
    "Public contract for LicensingConfig."

    model_config = ConfigDict(extra="forbid")
    mode: Literal["personal", "commercial-safe", "permissive-research"] = "personal"


class LoggingConfig(BaseModel):
    "Public contract for LoggingConfig."

    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    json_output: bool = Field(default=False, alias="json")


class AppConfig(BaseModel):
    """Application configuration; secrets are intentionally not fields here."""

    model_config = ConfigDict(extra="forbid")
    schema_version: int = 1
    workspace: str | None = None
    hardware_profile: HardwareProfileName | None = None
    providers: dict[Capability, ProviderPreference | list[ProviderPreference]] = Field(
        default_factory=dict
    )
    jobs: JobsConfig = Field(default_factory=JobsConfig)
    licensing: LicensingConfig = Field(default_factory=LicensingConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    internet_check: bool = True

    @field_validator("providers", mode="before")
    @classmethod
    def normalize_provider_keys(cls, value: Any) -> Any:
        "Perform the normalize provider keys operation."
        if not isinstance(value, dict):
            return value
        normalized: dict[str, Any] = {}
        for key, item in value.items():
            normalized[str(key).lower()] = item
        return normalized

    def provider_preferences(self, capability: Capability) -> list[ProviderPreference]:
        """Return ordered preferences for a capability, preserving YAML order."""
        value = self.providers.get(capability)
        if value is None:
            return []
        return value if isinstance(value, list) else [value]

    def provider_preference(self, capability: Capability) -> ProviderPreference | None:
        """Return the first preference for callers using the original singular API."""
        preferences = self.provider_preferences(capability)
        return preferences[0] if preferences else None
