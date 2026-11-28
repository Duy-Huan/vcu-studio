"""Regression: no code path may produce, accept or publish a video of 60s or less."""

from pathlib import Path
from typing import Any

import pytest

from vcu_studio.core.duration_policy import DurationError, DurationPolicy
from vcu_studio.core.lore_manager import LoreManager
from vcu_studio.core.models import EpisodeCommit
from vcu_studio.engines.shot_director import plan_shots
from vcu_studio.engines.tts_engine import TimelineEntry
from vcu_studio.engines.video_editor import DurationGateError, enforce_gate

P = DurationPolicy()


def test_gate_1_policy_never_allows_60s() -> None:
    assert P.classify(60.0) == "too_short" and P.classify(61.0) == "ok"


def test_gate_2_lore_refuses_one_minute_episode(lore: LoreManager) -> None:
    commit = EpisodeCommit(
        title="t", summary="s", characters=["cau_vang"], location_id="quan_tra_da_dau_ngo", duration_sec=60.0
    )
    with pytest.raises(DurationError):
        lore.commit_episode(commit)


def test_gate_3_shot_plan_always_extends_past_one_minute(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    from vcu_studio.core.script_models import EpisodeScript

    script = EpisodeScript.model_validate(sample_script)
    for end in (10.0, 30.0, 55.0, 59.0, 60.4):
        tl = [
            TimelineEntry(index=0, layer="banter", character_id="cau_vang", text="x", start=0.0, end=end, wav=Path("w"))
        ]
        plan = plan_shots(script, tl, lore.load_bible(), P, lambda p: True, {})
        assert plan.total_sec > 61.0


def test_gate_4_final_probe_rejects() -> None:
    for bad in (0.5, 59.99, 60.0):
        with pytest.raises(DurationGateError):
            enforce_gate(P, bad)
