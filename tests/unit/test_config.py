from pathlib import Path

import pytest

from vcu_studio.config import (
    ConfigError,
    StudioConfig,
    load_config,
    project_root,
    reset_config,
    save_config,
    set_config_value,
)


def test_defaults() -> None:
    c = StudioConfig()
    assert c.channel_name == "Anh em Vườn Cừa" and c.village_name == "Vườn Cừa"
    assert c.duration.min_sec == 61.0 and c.tiktok_visibility == "private"


def test_project_root_env(root: Path) -> None:
    assert project_root() == root


def test_project_root_cwd(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("VCU_HOME", raising=False)
    monkeypatch.chdir(tmp_path)
    assert project_root() == tmp_path.resolve()


def test_load_missing_returns_defaults(tmp_path: Path) -> None:
    assert load_config(tmp_path) == StudioConfig()


def test_save_load_roundtrip_and_backup(tmp_path: Path) -> None:
    c = StudioConfig(tts_engine="f5_tts")
    save_config(tmp_path, c)
    save_config(tmp_path, c.model_copy(update={"web_port": 9000}))
    assert load_config(tmp_path).web_port == 9000
    assert len(list((tmp_path / "data" / "backups").iterdir())) == 1


def test_load_non_mapping(tmp_path: Path) -> None:
    (tmp_path / "config.yaml").write_text("- a\n- b\n")
    with pytest.raises(ConfigError):
        load_config(tmp_path)


def test_load_invalid_values(tmp_path: Path) -> None:
    (tmp_path / "config.yaml").write_text("duration:\n  min_sec: 50\n")
    with pytest.raises(ConfigError):
        load_config(tmp_path)


def test_load_empty_file(tmp_path: Path) -> None:
    (tmp_path / "config.yaml").write_text("")
    assert load_config(tmp_path) == StudioConfig()


def test_set_value_simple_and_nested() -> None:
    c = set_config_value(StudioConfig(), "tts_engine", "f5_tts")
    assert c.tts_engine == "f5_tts"
    c = set_config_value(c, "duration.min_sec", "65")
    assert c.duration.min_sec == 65.0
    c = set_config_value(c, "web_port", "9001")
    assert c.web_port == 9001


def test_set_value_unknown_key() -> None:
    with pytest.raises(ConfigError):
        set_config_value(StudioConfig(), "nope", "1")
    with pytest.raises(ConfigError):
        set_config_value(StudioConfig(), "duration.nope", "1")
    with pytest.raises(ConfigError):
        set_config_value(StudioConfig(), "tts_engine.x", "1")


def test_set_value_rejects_sub_minute() -> None:
    with pytest.raises(ConfigError):
        set_config_value(StudioConfig(), "duration.min_sec", "60")


def test_set_value_rejects_bad_literal() -> None:
    with pytest.raises(ConfigError):
        set_config_value(StudioConfig(), "tiktok_visibility", "everyone")


def test_reset(tmp_path: Path) -> None:
    save_config(tmp_path, StudioConfig(web_port=1234))
    assert reset_config(tmp_path) == StudioConfig()
    assert load_config(tmp_path).web_port == 8765


def test_season_default_and_values() -> None:
    from vcu_studio.config import StudioConfig

    assert StudioConfig().season == "auto"
    assert StudioConfig(season="winter").season == "winter"
    with pytest.raises(ValueError):
        StudioConfig(season="monsoon")  # type: ignore[arg-type]
