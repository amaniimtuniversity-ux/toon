"""Deterministic layered configuration loader.

Precedence (low to high): built-in defaults, selected profile, YAML file,
TOONFORGE_* environment variables, then explicit CLI overrides.
"""

from __future__ import annotations

import copy
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from toonforge.config.schema import AppConfig
from toonforge.config.secrets import environment_overrides, parse_env_file

DEFAULTS: dict[str, Any] = {
    "schema_version": 1,
    "workspace": None,
    "hardware_profile": None,
    "providers": {},
    "jobs": {
        "default_time_budget_seconds": None,
        "max_retries": 3,
        "retry_base_seconds": 0.25,
        "retry_max_seconds": 30.0,
    },
    "licensing": {"mode": "personal"},
    "logging": {"level": "INFO", "json": False},
    "internet_check": True,
}


def deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively merge mappings without mutating either input."""
    result = copy.deepcopy(dict(base))
    for key, value in override.items():
        current = result.get(key)
        if isinstance(value, Mapping) and isinstance(current, Mapping):
            result[key] = deep_merge(current, value)
        else:
            result[key] = copy.deepcopy(value)
    return result


class ConfigLoader:
    """Load and validate configuration from independent sources."""

    def __init__(self, package_root: Path | None = None) -> None:
        self.package_root = package_root or Path(__file__).resolve().parents[3]
        self.config_root = self.package_root / "config"
        if not (self.config_root / "default.yaml").is_file():
            # Non-editable installations carry the same YAML as package data.
            self.config_root = Path(__file__).resolve().parent

    def _read_yaml(self, path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        value = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(value, dict):
            raise ValueError(f"Configuration root must be a mapping: {path}")
        return value

    def load(
        self,
        config_path: Path | None = None,
        profile: str | None = None,
        environ: Mapping[str, str] | None = None,
        cli_overrides: Mapping[str, Any] | None = None,
    ) -> AppConfig:
        """Return a validated configuration from the documented layers."""
        env = environ if environ is not None else os.environ
        if config_path is None and env.get("TOONFORGE_CONFIG"):
            config_path = Path(env["TOONFORGE_CONFIG"])
        profile = profile or env.get("TOONFORGE_PROFILE")
        data = copy.deepcopy(DEFAULTS)
        default_path = self.config_root / "default.yaml"
        data = deep_merge(data, self._read_yaml(default_path))
        if profile:
            profile_path = self.config_root / "profiles" / f"{profile}.yaml"
            data = deep_merge(data, self._read_yaml(profile_path))
        if config_path:
            data = deep_merge(data, self._read_yaml(config_path))
        # A dotenv file is a source of environment variables, never a secret store.
        dotenv_path = Path(env.get("TOONFORGE_ENV_FILE", ".env"))
        dotenv = parse_env_file(dotenv_path)
        merged_env = dict(dotenv)
        merged_env.update(env)
        data = deep_merge(data, environment_overrides(merged_env))
        if cli_overrides:
            data = deep_merge(data, cli_overrides)
        try:
            return AppConfig.model_validate(data)
        except ValueError as exc:
            raise ValueError(f"Invalid ToonForge configuration: {exc}") from exc


def load_config(**kwargs: Any) -> AppConfig:
    """Convenience wrapper around :class:`ConfigLoader`."""
    return ConfigLoader().load(**kwargs)
