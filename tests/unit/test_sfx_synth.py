from pathlib import Path
from typing import Any

from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines import sfx_synth
from vcu_studio.engines.tts_engine import TimelineEntry


def test_ensure_sfx_pack_creates_all_wavs_and_is_idempotent(tmp_path: Path) -> None:
    created = sfx_synth.ensure_sfx_pack(tmp_path)
    assert len(created) == len(sfx_synth.GENERATORS)
    assert all(p.exists() and p.stat().st_size > 1000 for p in created)
    assert sfx_synth.ensure_sfx_pack(tmp_path) == []


def _timeline(script: EpisodeScript) -> list[TimelineEntry]:
    return [
        TimelineEntry(
            index=i, layer=layer, character_id=line.character_id, text=line.text, start=i * 4.0, end=i * 4.0 + 3.0,
            wav=Path("x.wav"),
        )
        for i, (layer, line) in enumerate(script.ordered_lines())
    ]  # fmt: skip


def test_talking_about_a_thing_makes_no_sound(tmp_path: Path, sample_script: dict[str, Any]) -> None:
    sfx_synth.ensure_sfx_pack(tmp_path)
    sample_script["banter"][0]["text"] = "Xe máy chạy ngang, ghế gãy rắc, ting ting, điện thoại rung, rót trà đá!"
    sample_script["banter"][1]["action"] = (
        "snaps her debt ledger shut and sparkles with joy while the team sits on stools"
    )
    for layer in ("hook", "banter", "twist", "post_credit"):
        for line in sample_script[layer]:
            line.pop("beat", None)
    script = EpisodeScript.model_validate(sample_script)
    assert sfx_synth.detect_context_foley(script, _timeline(script), tmp_path) == []


def test_only_real_actions_get_a_sound_at_their_moment(tmp_path: Path, sample_script: dict[str, Any]) -> None:
    sfx_synth.ensure_sfx_pack(tmp_path)
    for layer in ("hook", "banter", "twist", "post_credit"):
        for line in sample_script[layer]:
            line.pop("beat", None)
            line.pop("action", None)
    sample_script["hook"][0]["action"] = "slams the table loudly"
    sample_script["banter"][0]["beat"] = {"description": "the phone buzzes and its screen turns red", "seconds": 2.0}
    sample_script["banter"][1]["action"] = "a motorbike rushes past the stall"
    sample_script["banter"][2]["action"] = "the red stool breaks under him"
    sample_script["twist"][0]["action"] = "pours iced tea into the glasses"
    script = EpisodeScript.model_validate(sample_script)
    cues = sfx_synth.detect_context_foley(script, _timeline(script), tmp_path)
    assert [p.stem for p, _ in cues] == ["foley_table_slap", "foley_phone_buzz", "foley_motorbike_far"]  # at most 3
    index = next(i for i, (_, line) in enumerate(script.ordered_lines()) if line.beat)
    assert cues[1][1] == index * 4.0 + 3.0  # a beat sounds when the line ends, an action when it starts
    assert cues[0][1] == 0.2
    everything = sfx_synth.detect_context_foley(script, _timeline(script), tmp_path, max_events=9)
    assert [p.stem for p, _ in everything][3:] == ["foley_chair_crack", "foley_tea_pour"]
    assert sfx_synth.detect_context_foley(script, _timeline(script), tmp_path / "empty") == []
