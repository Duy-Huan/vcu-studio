"""Action beats: short non-verbal shots between lines so the story moves, optionally from another camera angle."""

from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from tests.unit.test_talk_video import FakeClient, FakeRunner

from vcu_studio.core.duration_policy import DurationPolicy
from vcu_studio.core.html_parser import parse_proposal
from vcu_studio.core.script_models import ActionBeat, EpisodeScript
from vcu_studio.engines import scene_angles as sa
from vcu_studio.engines import talk_video as tv
from vcu_studio.engines.tts_engine import ToneTtsBackend, synthesize_script

P = DurationPolicy()
FALL = "the red plastic chair snaps, the Chihuahua falls backwards and banknotes fly everywhere"


@pytest.fixture
def setup(tmp_path: Path, proposal_html: str, sample_script: dict[str, Any]):  # type: ignore[no-untyped-def]
    bible = parse_proposal(proposal_html, universe_name="U", village_name="V", channel_name="C")[0]
    plain = EpisodeScript.model_validate(sample_script)
    sample_script["banter"][0]["beat"] = {"description": FALL, "seconds": 3.0, "angle": "low_angle"}
    script = EpisodeScript.model_validate(sample_script)
    tts = synthesize_script(script, bible, ToneTtsBackend(3.1), tmp_path / "tts")
    return bible, plain, script, tts


def test_beat_schema() -> None:
    assert ActionBeat(description="x").seconds == 3.0 and ActionBeat(description="x").angle is None
    for bad in ({"description": ""}, {"description": "x", "seconds": 9}, {"description": "x", "angle": "aerial"}):
        with pytest.raises(ValueError):
            ActionBeat.model_validate(bad)


def test_beat_time_counts_towards_the_episode(setup) -> None:  # type: ignore[no-untyped-def]
    _, plain, script, tts = setup
    assert script.pause_total() == pytest.approx(plain.pause_total() + 3.0)
    line = next(i for i, (_, x) in enumerate(script.ordered_lines()) if x.beat)
    gap = tts.timeline[line + 1].start - tts.timeline[line].end
    assert gap == pytest.approx(script.ordered_lines()[line][1].pause_after_sec + 3.0, abs=0.01)


def test_beat_becomes_its_own_silent_segment(setup) -> None:  # type: ignore[no-untyped-def]
    bible, _, script, tts = setup
    segs = tv.plan_segments(script, tts.timeline, P).segments
    beat = next(s for s in segs if s.beat)
    assert beat.speaker is None and beat.action == FALL and beat.angle == "low_angle"
    assert beat.end - beat.start == pytest.approx(3.0)
    before = segs[beat.index - 1]
    assert before.speaker is not None and before.end == pytest.approx(beat.start)
    prompt = tv.talk_prompt(beat, script, bible)
    assert FALL in prompt and "nobody speaks" in prompt


def test_beat_on_the_last_line_comes_before_the_tail(setup) -> None:  # type: ignore[no-untyped-def]
    bible, _, script, _ = setup
    last = script.post_credit[-1].model_copy(update={"beat": ActionBeat(description="they run off", seconds=2.0)})
    changed = script.model_copy(update={"post_credit": [*script.post_credit[:-1], last]})
    tts = synthesize_script(changed, bible, ToneTtsBackend(3.1), Path(str(setup[3].dialogue_wav.parent / "b")))
    segs = tv.plan_segments(changed, tts.timeline, P).segments
    run = next(s for s in segs if s.action == "they run off")
    assert run.beat and segs[-1].start >= run.end - 1e-6 and not segs[-1].beat


def test_angle_beats_get_their_own_group_frame_and_do_not_break_continuity(setup, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    bible, _, script, tts = setup
    loc = next(x for x in bible.locations if x.id == script.location_id)
    for rel in [loc.scene_image, sa.angle_path(loc.id, "low_angle"), *map(tv.master_path, script.characters)]:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (90, 160), "gray" if "low" not in rel else "red").save(tmp_path / rel)
    client = FakeClient()
    plan = tv.TalkVideoEngine(tmp_path, client, FakeRunner()).render(script, tts, bible, P, tmp_path / "w")
    beat = next(s for s in tv.plan_segments(script, tts.timeline, P).segments if s.beat)
    casts = [g for g in client.graphs if any(n["class_type"] == "WanPhantomSubjectToVideo" for n in g.values())]
    stage_3d = [g for g in client.graphs if any(n["class_type"] == "TextEncodeQwenImageEditPlus" for n in g.values())]
    assert len(casts) == 1 and len(stage_3d) == 1  # 1 master stage + 1 3D-projected low_angle stage
    main = plan.shots[0].image
    assert plan.shots[beat.index].image != main
    assert plan.shots[beat.index].image.endswith("@low_angle.png")
    after = plan.shots[beat.index + 1]
    assert after.image.endswith(f"seg_{beat.index - 1:03d}_last.png")  # back to the main camera where it left off
    assert sa.angle_path(loc.id, "low_angle") in str(tv.cast_references(script, bible, "low_angle"))
    assert sa.ANGLES["low_angle"] in tv.cast_prompt(script, bible, "low_angle")
    # Second run reuses cached 3D angle stage PNG without calling Qwen-Image-Edit again
    again = FakeClient()
    tv.TalkVideoEngine(tmp_path, again, FakeRunner()).render(script, tts, bible, P, tmp_path / "w2")
    assert not any(n["class_type"] == "TextEncodeQwenImageEditPlus" for g in again.graphs for n in g.values())
    # Human-approved angle stage bypasses 3D projection completely
    approved_angle = tmp_path / tv.approved_stage_path(script.location_id, script.characters, "low_angle")
    approved_angle.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (tv.WIDTH, tv.HEIGHT), "green").save(approved_angle)
    approved_client = FakeClient()
    approved_plan = tv.TalkVideoEngine(tmp_path, approved_client, FakeRunner()).render(
        script, tts, bible, P, tmp_path / "w3"
    )
    assert approved_plan.shots[beat.index].image == str(approved_angle)
    assert not any(n["class_type"] == "TextEncodeQwenImageEditPlus" for g in approved_client.graphs for n in g.values())


def test_the_director_writes_each_listeners_reaction(setup) -> None:  # type: ignore[no-untyped-def]
    """Authored reactions beat the generic rotation: a listener's face must come from the story, not from a list."""
    bible, _, script, tts = setup
    index = next(i for i, (_, x) in enumerate(script.ordered_lines()) if x.character_id == "cau_vang")
    layer, line = script.ordered_lines()[index]
    authored = {"ba_tam": "slowly opens her debt ledger without looking up"}
    changed = [x.model_copy(update={"reactions": authored}) if x is line else x for x in getattr(script, layer)]
    script = script.model_copy(update={layer: changed})
    segs = tv.plan_segments(script, tts.timeline, P).segments
    seg = next(s for s in segs if s.speaker == "cau_vang" and s.reactions)
    prompt = tv.talk_prompt(seg, script, bible)
    assert "listens with mouth closed and slowly opens her debt ledger without looking up" in prompt
    other = next(c for c in script.characters if c not in ("cau_vang", "ba_tam"))
    assert other in script.characters and prompt.count("listens with mouth closed") == len(script.characters) - 1
