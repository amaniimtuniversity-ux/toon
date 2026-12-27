"""Injectable, non-logging sources for provider credentials.

Environment and dotenv sources are always available. Colab userdata and Kaggle
secret adapters are added only for the detected hosted environment. All hosted
access is lazy, so local tests and CLI startup do not require hosted SDKs.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Protocol

from toonforge.config.secrets import parse_env_file

SecretGetter = Callable[[str], str | None]


def _candidate_keys(provider: str) -> tuple[str, ...]:
    normalized = provider.strip().upper().replace("-", "_")
    return (
        f"{normalized}_API_KEY",
        normalized,
        f"TOONFORGE_{normalized}_API_KEY",
    )


class SecretSource(Protocol):
    """A source that returns a secret only when one is explicitly available."""

    def get(self, provider: str) -> str | None:
        """Return an available provider secret without exposing it."""
        ...


class EnvironmentSecretSource:
    """Read provider credentials from process environment variables."""

    def __init__(self, environ: Mapping[str, str] | None = None) -> None:
        self.environ = os.environ if environ is None else environ

    def get(self, provider: str) -> str | None:
        "Perform the get operation."
        for key in _candidate_keys(provider):
            value = self.environ.get(key)
            if value:
                return value
        return None


class DotEnvSecretSource:
    """Read credentials from a dotenv file without executing it."""

    def __init__(self, path: str | Path = ".env") -> None:
        self.path = Path(path)

    def get(self, provider: str) -> str | None:
        "Perform the get operation."
        values = parse_env_file(self.path)
        for key in _candidate_keys(provider):
            value = values.get(key)
            if value:
                return value
        return None


class ColabUserdataSecretSource:
    """Lazily read Colab userdata through an injectable getter or official SDK."""

    def __init__(self, getter: SecretGetter | None = None) -> None:
        self.getter = getter

    def get(self, provider: str) -> str | None:
        "Perform the get operation."
        if self.getter is not None:
            for key in _candidate_keys(provider):
                value = self.getter(key)
                if value:
                    return value
            return None
        try:
            from google.colab import userdata  # type: ignore[import-not-found]
        except ImportError:
            return None
        for key in _candidate_keys(provider):
            try:
                value = userdata.get(key)
            except Exception:
                continue
            if isinstance(value, str) and value:
                return value
        return None


class KaggleSecretSource:
    """Lazily read Kaggle secrets through an injectable getter or Kaggle CLI."""

    def __init__(self, getter: SecretGetter | None = None) -> None:
        self.getter = getter

    def get(self, provider: str) -> str | None:
        "Perform the get operation."
        if self.getter is not None:
            for key in _candidate_keys(provider):
                value = self.getter(key)
                if value:
                    return value
            return None
        executable = shutil.which("kaggle")
        if not executable:
            return None
        for key in _candidate_keys(provider):
            try:
                result = subprocess.run(
                    [executable, "secrets", "get", "-p", key],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                return None
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip()
        return None


class SecretSourceChain:
    """Return the first available secret in explicit source order."""

    def __init__(self, sources: Sequence[SecretSource]) -> None:
        self.sources = list(sources)

    def get(self, provider: str) -> str | None:
        "Perform the get operation."
        for source in self.sources:
            value = source.get(provider)
            if value:
                return value
        return None


def build_secret_source_chain(
    *,
    environment: str = "local",
    environ: Mapping[str, str] | None = None,
    dotenv_path: str | Path = ".env",
    colab_getter: SecretGetter | None = None,
    kaggle_getter: SecretGetter | None = None,
) -> SecretSourceChain:
    """Build environment → dotenv → detected hosted secret sources."""
    sources: list[SecretSource] = [
        EnvironmentSecretSource(environ),
        DotEnvSecretSource(dotenv_path),
    ]
    if environment == "colab":
        sources.append(ColabUserdataSecretSource(colab_getter))
    elif environment == "kaggle":
        sources.append(KaggleSecretSource(kaggle_getter))
    return SecretSourceChain(sources)
