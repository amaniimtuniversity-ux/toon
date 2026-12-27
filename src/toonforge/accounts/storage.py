"""Injectable account-storage boundary.

The default implementation is SQLite. Alternative backends must implement the
same small query/execute protocol; migrations remain backend-specific and are
tested independently.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol


class AccountStorage(Protocol):
    """Minimal persistence contract used by :class:`AccountService`."""

    def query(self, sql: str, parameters: tuple[Any, ...] = ()) -> Sequence[Any]:
        """Return rows supporting mapping access by column name."""
        ...

    def execute(self, sql: str, parameters: tuple[Any, ...] = ()) -> None:
        """Execute one write in a transaction."""
        ...
