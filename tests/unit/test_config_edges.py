from __future__ import annotations

from pathlib import Path

import pytest

from toonforge.config.loader import ConfigLoader, load_config


def test_config_profile_env_file_and_wrapper(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    config = tmp_path / "custom.yaml"
    config.write_text("jobs:\n  max_retries: 7\n", encoding="utf-8")
    dotenv = tmp_path / ".env"
    dotenv.write_text("TOONFORGE_LOG_LEVEL=ERROR\n", encoding="utf-8")
    loader = ConfigLoader()
    loaded = loader.load(
        config_path=config,
        profile="lite",
        environ={"TOONFORGE_CONFIG": str(config), "TOONFORGE_ENV_FILE": str(dotenv)},
    )
    assert loaded.jobs.max_retries == 7
    assert loaded.logging.level == "ERROR"
    assert loaded.hardware_profile.value == "LITE"
    assert (
        load_config(environ={"TOONFORGE_ENV_FILE": str(tmp_path / "missing-env")}).logging.level
        == "INFO"
    )


def test_packaged_config_fallback(tmp_path: Path) -> None:
    loader = ConfigLoader(package_root=tmp_path / "not-a-checkout")
    loaded = loader.load(profile="lite", environ={"TOONFORGE_ENV_FILE": str(tmp_path / "missing")})
    assert loaded.hardware_profile.value == "LITE"
    root = Path(__file__).resolve().parents[2]
    for source in (root / "config").rglob("*.yaml"):
        packaged = root / "src" / "toonforge" / "config" / source.relative_to(root / "config")
        assert packaged.read_bytes() == source.read_bytes()


def test_config_invalid_sources(tmp_path: Path) -> None:
    loader = ConfigLoader()
    assert loader._read_yaml(tmp_path / "missing.yaml") == {}
    invalid = tmp_path / "invalid.yaml"
    invalid.write_text("- not-a-mapping\n", encoding="utf-8")
    with pytest.raises(ValueError):
        loader._read_yaml(invalid)
    invalid.write_text("jobs:\n  max_retries: -1\n", encoding="utf-8")
    with pytest.raises(ValueError):
        loader.load(config_path=invalid, environ={})
