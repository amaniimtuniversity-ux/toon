"""Core domain primitives; no infrastructure imports."""

from toonforge.core import models
from toonforge.core.ids import new_id, new_uuid

__all__ = ["models", "new_id", "new_uuid"]
