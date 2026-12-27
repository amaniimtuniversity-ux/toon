from __future__ import annotations

import pytest

from toonforge.core.errors import ValidationError
from toonforge.jobs.checkpoints import CheckpointStore
from toonforge.jobs.pipeline import Pipeline, Stage
from toonforge.storage.workspace import Workspace


def test_pipeline_through_and_validation() -> None:
    def handler(ctx):
        return {"ok": {}}

    first = Stage("first", handler=handler, outputs=("ok",))
    second = Stage("second", handler=handler, outputs=("ok",), depends_on=("first",))
    third = Stage("third", handler=handler, outputs=("ok",), depends_on=("second",))
    pipeline = Pipeline("p", [first, second, third])
    assert [s.name for s in pipeline.through("second")] == ["first", "second"]
    with pytest.raises(ValidationError):
        pipeline.through("missing")
    with pytest.raises(ValidationError):
        Pipeline("bad", [Stage("a", handler=handler, depends_on=("missing",))])
    with pytest.raises(ValidationError):
        Pipeline("duplicate", [first, first])


def test_checkpoint_validation_and_corruption(workspace: Workspace) -> None:
    store = CheckpointStore(
        workspace, "12345678-1234-5678-1234-567812345678", "series_x", "episode_x"
    )
    with pytest.raises(ValueError):
        store.save_stage("bad/stage", {})
    with pytest.raises(ValueError):
        store.save_item("stage", "bad/item", {})
    store.save_stage("stage", {"ok": True})
    assert store.load_stage("stage") == {"ok": True}
    store.save_item("stage", "item", {"ok": True})
    assert store.item_exists("stage", "item")
    assert store.load_item("stage", "item") == {"ok": True}
    (store.root / "stage.json").write_text("not json")
    assert store.load_stage("stage") is None
    assert store.load_item("missing", "item") is None
