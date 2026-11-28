"""Regression: the >1 minute rule is wired into the script layer and cannot be weakened."""

from pathlib import Path
from typing import Any

import pytest

from vcu_studio.config import ConfigError, StudioConfig, set_config_value
from vcu_studio.core.duration_policy import DurationPolicy
from vcu_studio.core.lore_manager import LoreManager
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines.script_builder import build_director_brief, validate_script


def _estimate(script: dict[str, Any]) -> float:
    s = EpisodeScript.model_validate(script)
    return s.word_count() / 2.9 + s.pause_total()


def test_brief_demands_more_than_one_minute(lore: LoreManager) -> None:
    b = build_director_brief(lore.load_bible(), lore.load_state(), DurationPolicy())
    lo, hi = b.word_range
    assert lo / 2.9 > 60 and hi / 2.9 < 90
    assert b.min_sec > 60


def test_old_spec_range_125_175_words_is_rejected(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    """125-175 words (the retired 45-60s spec) must fail validation."""
    sample_script["banter"] = sample_script["banter"][:1]
    others = EpisodeScript.model_validate(sample_script).word_count() - len(sample_script["banter"][0]["text"].split())
    sample_script["banter"][0]["text"] = " ".join(["từ"] * (150 - others))
    assert EpisodeScript.model_validate(sample_script).word_count() == 150
    report = validate_script(
        EpisodeScript.model_validate(sample_script), lore.load_bible(), lore.load_state(), DurationPolicy()
    )
    assert not report.ok and report.errors[0].code == "DURATION_TOO_SHORT"


@pytest.mark.parametrize("floor", ["60", "45", "0"])
def test_policy_cannot_be_lowered_to_one_minute_or_less(floor: str) -> None:
    with pytest.raises(ConfigError):
        set_config_value(StudioConfig(), "duration.min_sec", floor)


def test_sample_episode_passes(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    assert 61 <= _estimate(sample_script) <= 90
    report = validate_script(
        EpisodeScript.model_validate(sample_script), lore.load_bible(), lore.load_state(), DurationPolicy()
    )
    assert report.ok


def test_brief_warns_about_missing_assets(lore: LoreManager, root: Path) -> None:
    b = build_director_brief(lore.load_bible(), lore.load_state(), DurationPolicy(), root=root)
    assert b.missing_assets
