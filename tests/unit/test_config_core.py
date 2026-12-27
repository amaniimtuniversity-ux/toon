from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from toonforge.config.loader import ConfigLoader, deep_merge
from toonforge.config.secrets import environment_overrides, parse_env_file, redact
from toonforge.core.ids import new_id
from toonforge.core.models import Character, EffectChain, EffectNode, EffectType, VoiceProfile


def test_deep_merge_and_layers(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text(yaml.safe_dump({"jobs": {"max_retries": 8}, "logging": {"level": "DEBUG"}}))
    loader = ConfigLoader()
    loaded = loader.load(
        config_path=config,
        environ={"TOONFORGE_LOG_LEVEL": "WARNING"},
        cli_overrides={"jobs": {"max_retries": 2}},
    )
    assert loaded.jobs.max_retries == 2
    assert loaded.logging.level == "WARNING"
    assert deep_merge({"a": {"b": 1}}, {"a": {"c": 2}}) == {"a": {"b": 1, "c": 2}}


def test_env_and_redaction(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("TOONFORGE_LOG_LEVEL=DEBUG\nQUOTED='hello'\n", encoding="utf-8")
    assert parse_env_file(env_file)["QUOTED"] == "hello"
    values = environment_overrides(
        {"TOONFORGE_INTERNET_CHECK": "false", "TOONFORGE_LICENSE_MODE": "commercial-safe"}
    )
    assert values["internet_check"] is False
    assert values["licensing"]["mode"] == "commercial-safe"
    assert redact({"api_key": "secret", "nested": {"password": "secret", "safe": 1}}) == {
        "api_key": "[REDACTED]",
        "nested": {"password": "[REDACTED]", "safe": 1},
    }


def test_domain_validation_and_ids() -> None:
    assert new_id("char").startswith("char_")
    with pytest.raises(ValueError):
        new_id("../bad")
    character = Character(id="c", series_id="s", name="चिंटू", normalized_name="चिंटू")
    assert character.schema_version == 1
    with pytest.raises(ValueError):
        VoiceProfile(id="v", series_id="s", name="clone", cloned=True)
    chain = EffectChain(nodes=[EffectNode(kind=EffectType.VOLUME, parameters={"gain_db": -3})])
    assert chain.model_dump(mode="json")["nodes"][0]["kind"] == "volume"
