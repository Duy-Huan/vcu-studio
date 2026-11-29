from pathlib import Path
from typing import Any

import pytest

from vcu_studio.core.duration_policy import DurationError, DurationPolicy
from vcu_studio.core.html_parser import parse_proposal
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines import scene_angles as sa
from vcu_studio.engines.shot_director import CUTAWAY_SEC, HOLD_CHUNK_SEC, plan_shots
from vcu_studio.engines.tts_engine import TimelineEntry, ToneTtsBackend, synthesize_script

P = DurationPolicy()


@pytest.fixture
def setup(tmp_path: Path, proposal_html: str, sample_script: dict[str, Any]):  # type: ignore[no-untyped-def]
    bible = parse_proposal(proposal_html, universe_name="U", village_name="V", channel_name="C")[0]
    script = EpisodeScript.model_validate(sample_script)
    tts = synthesize_script(script, bible, ToneTtsBackend(2.9), tmp_path)
    return bible, script, tts


def test_plan_covers_timeline_and_enforces_minimum(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts = setup
    plan = plan_shots(script, tts.timeline, bible, P, lambda p: True, {})
    assert plan.shots[0].shot_type == "wide_establishing" and plan.shots[0].image.startswith("assets/scenes/")
    assert plan.shots[1].shot_type == "closeup_dynamic" and plan.shots[1].image.startswith("assets/keyframes/")
    assert plan.shots[-1].shot_type == "hold" and plan.shots[-1].end == plan.total_sec
    assert plan.shots[0].start == 0.0
    for a, b in zip(plan.shots, plan.shots[1:], strict=False):
        assert a.end == pytest.approx(b.start)
    assert 61.0 < plan.total_sec <= 90.0


def test_short_audio_is_extended_to_over_one_minute(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts = setup
    short = [
        TimelineEntry(
            index=i,
            layer="banter",
            character_id="cau_vang",
            text="x",
            start=i * 4.0,
            end=i * 4.0 + 3.5,
            wav=Path("x.wav"),
        )
        for i in range(8)
    ]  # ends at 39.5s
    plan = plan_shots(script, short, bible, P, lambda p: True, {})
    assert plan.extended_sec > 20 and plan.total_sec >= 61.5
    holds = [s for s in plan.shots if s.shot_type == "hold"]
    assert plan.shots[-1].shot_type == "hold" and holds[-1].end - holds[0].start > 20


def test_too_long_is_rejected(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, _ = setup
    long = [
        TimelineEntry(
            index=0, layer="banter", character_id="cau_vang", text="x", start=0.0, end=95.0, wav=Path("x.wav")
        )
    ]
    with pytest.raises(DurationError) as ei:
        plan_shots(script, long, bible, P, lambda p: True, {})
    assert ei.value.code == "DURATION_TOO_LONG"


def test_missing_character_art_falls_back_to_scene_crop(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts = setup
    plan = plan_shots(script, tts.timeline, bible, P, lambda p: "scenes" in p, {})
    shot = plan.shots[1]
    assert shot.image.startswith("assets/scenes/") and shot.shot_type == "closeup_dynamic"
    assert 0.0 < shot.focus[0] < 1.0 and 0.0 < shot.focus[1] < 1.0


def test_slots_and_lip_clips(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts = setup
    plan = plan_shots(script, tts.timeline, bible, P, lambda p: False, {1: Path("clip.mp4")})
    assert plan.shots[1].lip_clip == "clip.mp4"
    xs = {s.speaker: s.focus[0] for s in plan.shots if s.speaker}
    assert len(set(xs.values())) == 3  # three speakers occupy left / center / right
    two = script.model_copy(update={"characters": ["cau_vang", "meo_muop"]})
    plan2 = plan_shots(two, tts.timeline, bible, P, lambda p: False, {})
    assert {s.speaker for s in plan2.shots if s.speaker} >= {"cau_vang"}
    one = script.model_copy(update={"characters": ["cau_vang"]})
    assert plan_shots(one, tts.timeline, bible, P, lambda p: False, {}).shots
    many = script.model_copy(update={"characters": ["cau_vang", "meo_muop", "ba_tam", "cu_ti"]})
    assert plan_shots(many, tts.timeline, bible, P, lambda p: False, {}).shots


def test_closeups_prefer_location_keyframe(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts = setup
    plan = plan_shots(script, tts.timeline, bible, P, lambda p: True, {})
    shot = plan.shots[1]
    assert shot.image == f"assets/keyframes/{script.location_id}/{shot.speaker}.png"
    assert shot.focus == (0.5, 0.45)
    hero_only = plan_shots(script, tts.timeline, bible, P, lambda p: "keyframes" not in p, {})
    assert hero_only.shots[1].image.startswith("assets/characters/")


def _contiguous(plan) -> None:  # type: ignore[no-untyped-def]
    assert [s.index for s in plan.shots] == list(range(len(plan.shots)))
    for a, b in zip(plan.shots, plan.shots[1:], strict=False):
        assert a.end == pytest.approx(b.start)


def test_no_scene_angles_keeps_a_single_master_hold(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts = setup
    plan = plan_shots(script, tts.timeline, bible, P, lambda p: p.count("/") < 3, {})  # no angle folder
    assert not any(s.shot_type == "cutaway" for s in plan.shots)
    assert [s.shot_type for s in plan.shots].count("hold") == 1
    assert plan.shots[-1].image.endswith(f"{script.location_id}.png")


def test_scene_angles_add_cutaways_and_a_moving_tail(setup) -> None:  # type: ignore[no-untyped-def]
    """Multi-angle coverage: a cutaway at each new act (twist, post-credit) and a tail that cycles camera set-ups."""
    bible, script, tts = setup
    clips = {e.index: Path(f"clip{e.index}.mp4") for e in tts.timeline}
    plan = plan_shots(script, tts.timeline, bible, P, lambda p: True, clips)
    _contiguous(plan)
    assert plan.shots[0].shot_type == "wide_establishing" and plan.shots[1].shot_type == "closeup_dynamic"
    cuts = [i for i, s in enumerate(plan.shots) if s.shot_type == "cutaway"]
    assert len(cuts) == 2  # banter->twist and twist->post_credit; hook->banter already opened on the wide shot
    for i in cuts:
        cut, after = plan.shots[i], plan.shots[i + 1]
        angle = cut.image.split("/")[-1].removesuffix(".png")
        assert cut.image == sa.angle_path(script.location_id, angle) and cut.speaker is None
        assert cut.end - cut.start == pytest.approx(CUTAWAY_SEC) and cut.lip_clip is None
        move = sa.CAMERA_MOVES[angle]
        assert (cut.zoom_from, cut.zoom_to, cut.focus) == (move.zoom_from, move.zoom_to, move.focus)
        # the speaker's lip clip resumes where the voice-over left it
        assert after.shot_type == "closeup_dynamic" and after.clip_offset == pytest.approx(CUTAWAY_SEC)
        assert after.lip_clip is not None and after.layer == cut.layer
    assert plan.shots[cuts[0]].image != plan.shots[cuts[1]].image  # angles rotate, never the same twice
    holds = [s for s in plan.shots if s.shot_type == "hold"]
    assert all(s.end - s.start <= HOLD_CHUNK_SEC + 1e-6 for s in holds)
    assert holds[-1].end == plan.total_sec and 61.0 < plan.total_sec <= 90.0
    assert all(a.image != b.image for a, b in zip(holds, holds[1:], strict=False))  # every tail cut is a new angle


def test_short_lines_get_no_cutaway(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, _ = setup
    layers = ["hook", "banter", "twist", "post_credit"]
    quick = [
        TimelineEntry(
            index=i,
            layer=layers[i],
            character_id="cau_vang",
            text="x",
            start=i * 2.0,
            end=i * 2.0 + 1.5,
            wav=Path("x.wav"),
        )
        for i in range(4)
    ]  # 2 s per line: too short to split
    plan = plan_shots(script, quick, bible, P, lambda p: True, {})
    assert not any(s.shot_type == "cutaway" for s in plan.shots)
    assert all(s.clip_offset == 0.0 for s in plan.shots)
    _contiguous(plan)
