"""Secret redaction and environment-file parsing."""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

SENSITIVE_KEY = re.compile(
    r"(password|passwd|secret|token|api[_-]?key|authorization|credential)", re.I
)


def redact(value: Any, key: str = "") -> Any:
    """Recursively redact values whose key looks sensitive."""
    if SENSITIVE_KEY.search(key):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {str(k): redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(item, key) for item in value]
    if isinstance(value, tuple):
        return tuple(redact(item, key) for item in value)
    return value


def redact_text(value: str) -> str:
    """Redact common credential assignments embedded in provider errors."""
    return re.sub(
        r"(?i)(api[_-]?key|token|secret|authorization|password)(\s*[:=]\s*)[^\s,;]+",
        lambda match: match.group(1) + match.group(2) + "[REDACTED]",
        value,
    )


def parse_env_file(path: Path) -> dict[str, str]:
    """Parse a small dotenv file without executing it."""
    if not path.exists():
        return {}
    result: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        result[key] = value
    return result


def environment_overrides(environ: dict[str, str] | None = None) -> dict[str, Any]:
    """Translate TOONFORGE_* variables into configuration overrides."""
    env = os.environ if environ is None else environ
    result: dict[str, Any] = {}
    mapping: dict[str, tuple[str, Callable[[str], Any]]] = {
        "TOONFORGE_WORKSPACE": ("workspace", str),
        "TOONFORGE_HARDWARE_PROFILE": ("hardware_profile", str),
        "TOONFORGE_LICENSE_MODE": ("licensing.mode", str),
        "TOONFORGE_LOG_LEVEL": ("logging.level", str),
        "TOONFORGE_INTERNET_CHECK": ("internet_check", lambda v: v.lower() in {"1", "true", "yes"}),
    }
    for env_key, (path, converter) in mapping.items():
        if env_key not in env:
            continue
        try:
            value: Any = converter(env[env_key])
        except (ValueError, TypeError) as exc:
            raise ValueError(f"Invalid {env_key}") from exc
        target = result
        parts = path.split(".")
        for part in parts[:-1]:
            target = target.setdefault(part, {})
        target[parts[-1]] = value
    return result
