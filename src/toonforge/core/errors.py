"""Domain errors with stable machine-readable codes."""

from __future__ import annotations


class ToonForgeError(Exception):
    """Base class for expected application errors."""

    code = "toonforge_error"

    def __init__(self, message: str, *, details: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ValidationError(ToonForgeError):
    "Domain exception for Validation failures."

    code = "validation_error"


class NotFoundError(ToonForgeError):
    "Domain exception for NotFound failures."

    code = "not_found"


class AlreadyExistsError(ToonForgeError):
    "Domain exception for AlreadyExists failures."

    code = "already_exists"


class AuthorizationError(ToonForgeError):
    "Domain exception for Authorization failures."

    code = "authorization_error"


class AuthenticationError(ToonForgeError):
    "Domain exception for Authentication failures."

    code = "authentication_error"


class AccountLockedError(AuthenticationError):
    "Domain exception for AccountLocked failures."

    code = "account_locked"


class SecretVaultError(ToonForgeError):
    "Domain exception for SecretVault failures."

    code = "secret_vault_error"


class ProviderError(ToonForgeError):
    "Domain exception for Provider failures."

    code = "provider_error"


class ProviderUnavailableError(ProviderError):
    "Domain exception for ProviderUnavailable failures."

    code = "provider_unavailable"


class RateLimitError(ProviderError):
    "Domain exception for RateLimit failures."

    code = "rate_limit"


class CircuitOpenError(ProviderError):
    "Domain exception for CircuitOpen failures."

    code = "circuit_open"


class JobError(ToonForgeError):
    "Domain exception for Job failures."

    code = "job_error"


class CheckpointError(JobError):
    "Domain exception for Checkpoint failures."

    code = "checkpoint_error"


class BundleError(ToonForgeError):
    "Domain exception for Bundle failures."

    code = "bundle_error"


class EffectValidationError(ValidationError):
    "Domain exception for EffectValidation failures."

    code = "effect_validation_error"


class FFmpegNotFoundError(ToonForgeError):
    "Domain exception for FFmpegNotFound failures."

    code = "ffmpeg_not_found"
