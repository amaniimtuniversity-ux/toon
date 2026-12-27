"""Backward-compatible entry point for :mod:`scripts.make_notebooks`."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.make_notebooks import PLATFORMS, build_notebook, generate, main  # noqa: E402

__all__ = ["PLATFORMS", "build_notebook", "generate", "main"]


if __name__ == "__main__":
    main()
