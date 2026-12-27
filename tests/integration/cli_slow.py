"""Test-only CLI wrapper that can pause the existing mock animation stage.

The production package is unchanged.  The delay is enabled only by the integration
test's environment variable so a real CLI subprocess can be killed deterministically.
"""

from __future__ import annotations

import os
import time

from toonforge.cli.main import app
from toonforge.jobs.episode import MockEpisodePipeline

_original_animation = MockEpisodePipeline.animation


def _slow_animation(self, ctx):
    marker = ctx.episode_dir / "animation-started"
    marker.write_text("animation started", encoding="utf-8")
    if os.environ.get("TOONFORGE_TEST_SLOW_ANIMATION") == "1":
        time.sleep(60)
    return _original_animation(self, ctx)


MockEpisodePipeline.animation = _slow_animation


if __name__ == "__main__":
    app()
