#!/usr/bin/env python3
"""Bootstrap ToonForge in Kaggle without downloading models."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (str(ROOT / "src"), str(ROOT)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from scripts.bootstrap_common import main  # noqa: E402

if __name__ == "__main__":
    main("kaggle")
