from __future__ import annotations

from pathlib import Path

import pytest

from toonforge.audio_fx.natural_language import effect_chain_schema
from toonforge.core.errors import ValidationError
from toonforge.providers.mock import MockProvider, schema_value, validate_mock_text


def test_schema_composition_constants_and_scalar_types() -> None:
    assert schema_value({"const": {"ok": True}}, "ignored") == {"ok": True}
    assert schema_value({"enum": ["first", "second"]}, "ignored") == "first"
    assert schema_value({"oneOf": [{"type": "integer"}]}, "x") == 1
    assert schema_value({"anyOf": [{"type": "boolean"}]}, "x") is True
    assert schema_value({"allOf": [{"type": "null"}]}, "x") is None
    assert isinstance(schema_value({"type": ["null", "string"]}, "x"), str)
    assert schema_value({"type": "null"}, "x") is None
    with pytest.raises(ValidationError, match="deeply nested"):
        schema_value({}, "x", depth=9)


def test_schema_string_and_number_constraints() -> None:
    assert schema_value({"type": "string", "format": "uri"}, "x").startswith("https://")
    assert len(schema_value({"type": "string", "minLength": 100}, "x")) == 100
    with pytest.raises(ValidationError, match="string length"):
        schema_value({"type": "string", "minLength": 5, "maxLength": 2}, "x")
    assert schema_value({"type": "integer", "exclusiveMinimum": 4, "maximum": 10}, "x") == 5
    assert schema_value({"type": "number", "exclusiveMaximum": 5}, "x") < 5
    assert schema_value({"type": "integer", "minimum": 1, "maximum": 0}, "x") == 0
    assert schema_value({"type": "number", "minimum": 10, "maximum": 5}, "x") == 5


def test_schema_object_and_array_fail_closed() -> None:
    with pytest.raises(ValidationError, match="properties"):
        schema_value({"type": "object", "properties": []}, "x")
    with pytest.raises(ValidationError, match="not allowed"):
        schema_value(
            {
                "type": "object",
                "properties": {},
                "required": ["missing"],
                "additionalProperties": False,
            },
            "x",
        )
    value = schema_value(
        {
            "type": "object",
            "properties": {},
            "required": ["generated"],
            "additionalProperties": {"type": "string"},
        },
        "x",
    )
    assert isinstance(value["generated"], str)
    with pytest.raises(ValidationError, match="array item"):
        schema_value({"type": "array", "minItems": 2, "maxItems": 1}, "x")
    assert len(schema_value({"type": "array", "items": [1]}, "x")) == 1


def test_mock_text_rejects_invalid_schema_and_non_object_root() -> None:
    with pytest.raises(ValidationError, match="Invalid JSON Schema"):
        validate_mock_text({"title": "x"}, {"type": "object", "properties": []})
    with pytest.raises(ValidationError, match="root must produce an object"):
        MockProvider().generate_text("x", {"type": "string"})
    result = MockProvider().generate_text("something else", effect_chain_schema())
    assert result["nodes"][0]["kind"] == "volume"


def test_mock_audio_fallbacks(tmp_path: Path) -> None:
    provider = MockProvider()
    transcript = provider.transcribe(tmp_path / "missing.wav")
    assert transcript[0].end == 1.0
    assert provider.align(tmp_path / "missing.wav", []) == []
