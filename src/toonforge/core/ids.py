"""ID helpers with stable, filesystem-safe identifiers."""

from __future__ import annotations

import uuid


def new_uuid() -> str:
    """Return a random RFC 4122 UUID string."""
    return str(uuid.uuid4())


def new_id(prefix: str) -> str:
    """Return an ID with a short, safe prefix for logs and filenames."""
    if not prefix or not prefix.replace("_", "").isalnum():
        raise ValueError("ID prefix must be alphanumeric")
    return f"{prefix}_{new_uuid().replace('-', '')[:24]}"
