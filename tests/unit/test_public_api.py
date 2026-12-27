from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_public_source_definitions_have_docstrings_and_annotations() -> None:
    missing_docstrings: list[str] = []
    missing_annotations: list[str] = []
    for path in (ROOT / "src" / "toonforge").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if node.name.startswith("_"):
                continue
            location = f"{path.relative_to(ROOT)}:{node.lineno}:{node.name}"
            if not ast.get_docstring(node):
                missing_docstrings.append(location)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                arguments = [
                    argument
                    for argument in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]
                    if argument.arg not in {"self", "cls"}
                ]
                if node.args.vararg:
                    arguments.append(node.args.vararg)
                if node.args.kwarg:
                    arguments.append(node.args.kwarg)
                if (
                    any(argument.annotation is None for argument in arguments)
                    or node.returns is None
                ):
                    missing_annotations.append(location)
    assert not missing_docstrings, missing_docstrings
    assert not missing_annotations, missing_annotations
