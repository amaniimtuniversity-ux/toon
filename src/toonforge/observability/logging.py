"""Structured logging with recursive secret redaction."""

from __future__ import annotations

import logging
import sys
from typing import Any

from toonforge.config.secrets import redact


def configure_logging(level: str = "INFO", *, json_output: bool = False) -> None:
    "Perform the configure logging operation."
    del json_output  # Rich/CLI rendering owns presentation; logs remain structured key=value.
    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO), stream=sys.stderr)


def get_logger(name: str) -> logging.Logger:
    "Return logger."
    return logging.getLogger(name)


def redact_secrets(value: Any) -> Any:
    "Perform the redact secrets operation."
    return redact(value)
