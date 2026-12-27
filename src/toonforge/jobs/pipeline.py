"""DAG pipeline declarations and topological ordering."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from toonforge.core.errors import ValidationError

if TYPE_CHECKING:
    from toonforge.jobs.context import StageContext


@dataclass(frozen=True)
class Stage:
    """A unit with declared inputs/outputs and an injected handler."""

    name: str
    handler: Callable[[StageContext], dict[str, Any]] = field(repr=False)
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = ()
    provider: str = ""
    model_version: str = ""
    parameters: Mapping[str, Any] = field(default_factory=dict)


class Pipeline:
    """A validated directed acyclic graph of stages."""

    def __init__(self, name: str, stages: list[Stage]) -> None:
        self.name = name
        self.stages = stages
        names = [stage.name for stage in stages]
        if len(names) != len(set(names)):
            raise ValidationError("Pipeline stage names must be unique")
        known = set(names)
        for stage in stages:
            missing = set(stage.depends_on) - known
            if missing:
                raise ValidationError(f"Stage {stage.name} has unknown dependencies: {missing}")
        self.by_name = {stage.name: stage for stage in stages}

    def ordered(self) -> list[Stage]:
        """Return a stable topological order or reject cycles."""
        temporary: set[str] = set()
        permanent: set[str] = set()
        result: list[Stage] = []

        def visit(name: str) -> None:
            "Perform the visit operation."
            if name in permanent:
                return
            if name in temporary:
                raise ValidationError(f"Pipeline contains a cycle at {name}")
            temporary.add(name)
            for dependency in self.by_name[name].depends_on:
                visit(dependency)
            temporary.remove(name)
            permanent.add(name)
            result.append(self.by_name[name])

        for stage in self.stages:
            visit(stage.name)
        return result

    def through(self, target: str) -> list[Stage]:
        "Perform the through operation."
        ordered = self.ordered()
        names = [stage.name for stage in ordered]
        if target not in names:
            raise ValidationError(f"Unknown pipeline stage: {target}")
        # Include only the target's transitive dependencies, preserving DAG order.
        required: set[str] = set()

        def collect(name: str) -> None:
            "Perform the collect operation."
            if name in required:
                return
            required.add(name)
            for dependency in self.by_name[name].depends_on:
                collect(dependency)

        collect(target)
        return [stage for stage in ordered if stage.name in required]
