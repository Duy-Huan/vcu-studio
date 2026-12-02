"""Film-style storyboard: every shot has its own opening picture built from the locked masters, no drift chaining."""

from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from tests.unit.test_talk_video import FakeClient, FakeRunner

from vcu_studio.core.duration_policy import DurationPolicy
from vcu_studio.core.html_parser import parse_proposal
from vcu_studio.core.script_models import CameraShot, EpisodeScript
from vcu_studio.engines import scene_angles as sa
from vcu_studio.engines import storyboard as sb
from vcu_studio.engines import talk_video as tv
from vcu_studio.engines.image_gen import CameraModels, appearance_of
from vcu_studio.engines.tts_engine import ToneTtsBackend, synthesize_script

P = DurationPolicy()


class BoardClient(FakeClient):
    """Returns a real PNG for picture graphs so frames can be re-used and put on a contact sheet."""

    def run(self, workflow: dict[str, Any]) -> bytes:
        data = super().run(workflow)
        if any(n["class_type"] == "SaveImage" for n in workflow.values()):
            import io

            buf = io.BytesIO()
            Image.new("RGB", (768, 1344), "green").save(buf, "PNG")
            return buf.getvalue()
        return data


def _shot(chars: list[str], staging: str = "stands by the river", **kw: Any) -> dict[str, Any]:
    return {"characters": chars, "staging": staging, **kw}


@pytest.fixture
def setup(tmp_path: Path, proposal_html: str, sample_script: dict[str, Any]):  # type: ignore[no-untyped-def]
    bible = parse_proposal(proposal_html, universe_name="U", village_name="V", channel_name="C")[0]
    other = next(loc.id for loc in bible.locations if loc.id != sample_script["location_id"])
    for layer in ("hook", "banter", "twist", "post_credit"):
        for line in sample_script[layer]:
            line["shot"] = _shot([line["character_id"]], f"close on the speaker in the {layer}", framing="close_up")
    sample_script["banter"][0]["shot"] = _shot(["cau_vang", "meo_muop"], "they face each other over the table")
    sample_script["banter"][1]["shot"] = _shot(
        ["cau_vang", "meo_muop", "ba_tam"], "wide shot of all three", framing="wide", location=other
    )
    sample_script["banter"][2]["shot"] = _shot(["meo_muop"], "listening face while another voice is heard off screen")
    sample_script["banter"][0]["beat"] = {
        "description": "the chair snaps",
        "seconds": 3.0,
        "shot": _shot(["cau_vang"], "the red stool breaks and he topples backwards", framing="wide"),
    }
    script = EpisodeScript.model_validate(sample_script)
    tts = synthesize_script(script, bible, ToneTtsBackend(3.1), tmp_path / "tts")
    for c in bible.characters:
        p = tmp_path / tv.master_path(c.id)
        p.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (90, 160), "gray").save(p)
    for loc in bible.locations:
        for rel in (loc.scene_image, sa.angle_path(loc.id, "reverse")):
            (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (90, 160), "blue").save(tmp_path / rel)
    return bible, script, tts, tmp_path, other


def test_shot_schema() -> None:
    shot = CameraShot(characters=["a"], staging="x")
    assert (shot.framing, shot.take, shot.location, shot.angle) == ("medium", 0, None, None)
    for bad in (
        {"characters": [], "staging": "x"},
        {"characters": ["a", "b", "c", "d"], "staging": "x"},
        {"characters": ["a", "a"], "staging": "x"},
        {"characters": ["a"], "staging": ""},
    ):
        with pytest.raises(ValueError):
            CameraShot.model_validate(bad)


def test_a_storyboard_is_all_or_nothing(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts, _, _ = setup
    assert sb.is_storyboarded(script)
    segments = tv.plan_segments(script, tts.timeline, P).segments
    shots = sb.shots_for(segments)
    assert len(shots) == len(segments)
    beat = next(i for i, s in enumerate(segments) if s.beat)
    assert shots[beat].staging.startswith("the red stool breaks")
    assert shots[-1] == shots[-2]  # the tail stays on the last picture of the story
    plain = script.model_copy(update={"hook": [script.hook[0].model_copy(update={"shot": None})]})
    assert sb.is_storyboarded(plain)  # one forgotten shot is an error, not a silent fallback to the old style
    with pytest.raises(sb.StoryboardError, match="shot"):
        sb.shots_for(tv.plan_segments(plain, tts.timeline, P).segments)
    none = EpisodeScript.model_validate(
        {
            **script.model_dump(),
            **{
                k: [x.model_dump() | {"shot": None, "beat": None} for x in getattr(script, k)]
                for k in ("hook", "banter", "twist", "post_credit")
            },
        }
    )
    assert not sb.is_storyboarded(none)


def test_unknown_names_are_rejected(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, _, root, _ = setup
    for bad, word in (
        (CameraShot(characters=["ghost"], staging="x"), "ghost"),
        (CameraShot(characters=["cau_vang"], staging="x", location="moon"), "moon"),
    ):
        with pytest.raises(sb.StoryboardError, match=word):
            sb.validate_shot(bad, script, bible)


def test_keyframe_prompt_describes_each_picture_and_the_action(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, _, _, other = setup
    shot = script.banter[1].shot
    assert shot
    by = {c.id: c for c in bible.characters}
    prompt = sb.keyframe_prompt(shot, shot.characters[:2], bible, picture_of_scene=3)
    assert "Picture 1 (" + appearance_of(by["cau_vang"]) in prompt and "Picture 3" in prompt
    assert shot.staging in prompt and "wide shot" in prompt.lower() and "No text" in prompt
    assert "sitcom" not in prompt.lower()
    extend = sb.add_character_prompt(shot, "ba_tam", bible)
    assert appearance_of(by["ba_tam"]) in extend and "Picture 2" in extend and "unchanged" in extend


def test_dressed_character_is_described_by_the_outfit_picture(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, _, _, _ = setup
    shot = script.banter[1].shot
    assert shot
    by = {c.id: c for c in bible.characters}
    prompt = sb.keyframe_prompt(shot, shot.characters[:2], bible, picture_of_scene=3, dressed=set(shot.characters))
    assert "wearing exactly the clothes shown in Picture 1" in prompt
    assert appearance_of(by["cau_vang"]) not in prompt and "tank top" not in prompt
    extend = sb.add_character_prompt(shot, "ba_tam", bible, dressed=True)
    assert "pajama" not in extend and "clothes shown in Picture 2" in extend
    assert "holding a thick handwritten debt ledger" in extend  # props stay, only the clothes come from the picture


def test_species_keeps_props_and_drops_clothes() -> None:
    assert sb.without_clothes("a Pug dog with glasses, wearing a beige shirt, holding a vintage megaphone") == (
        "a Pug dog with glasses, holding a vintage megaphone"
    )
    assert sb.without_clothes("a Husky, wearing a helmet and a jacket") == "a Husky"
    assert sb.without_clothes("a plain cat") == "a plain cat"


def test_keyframe_workflow_takes_up_to_three_pictures() -> None:
    wf = sb.keyframe_workflow(["a.png", "b.png", "c.png"], "p", 5, CameraModels())
    nodes = list(wf.values())
    encoders = [n["inputs"] for n in nodes if n["class_type"] == "TextEncodeQwenImageEditPlus"]
    assert len(encoders) == 2 and all(f"image{i}" in encoders[0] for i in (1, 2, 3))
    loras = [n["inputs"]["lora_name"] for n in nodes if n["class_type"] == "LoraLoaderModelOnly"]
    assert loras == [CameraModels().speed_lora]  # the tested fast setting; no camera-pose lora here
    sampler = next(n for n in nodes if n["class_type"] == "KSampler")["inputs"]
    assert (sampler["steps"], sampler["cfg"], sampler["seed"]) == (4, 1.0, 5)
    assert any(n["class_type"] == "SaveImage" for n in nodes)


def test_board_renders_each_picture_once_with_a_review_sheet(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts, root, other = setup
    client = BoardClient()
    engine = tv.TalkVideoEngine(root, client, FakeRunner())
    board = engine.storyboard(script, tts, bible, P, root / "ep_002")
    segments = tv.plan_segments(script, tts.timeline, P).segments
    assert len(board.frames) == len(segments) and board.sheet.exists()
    assert all(p.exists() for p in board.frames)
    unique = {p for p in board.frames}
    three = 1  # the three-character shot needs a second pass to add the third character
    assert len(client.graphs) == len(unique) + three
    assert sb.board_dir(root / "ep_002" / "tmp" / "i2v") == sb.board_dir(root / "ep_002") == root / "ep_002/storyboard"
    again = BoardClient()
    tv.TalkVideoEngine(root, again, FakeRunner()).storyboard(script, tts, bible, P, root / "ep_002")
    assert again.graphs == []  # approved pictures are never re-rolled behind the director's back
    retake = script.hook[0].shot.model_copy(update={"take": 1})  # type: ignore[union-attr]
    changed = script.model_copy(update={"hook": [script.hook[0].model_copy(update={"shot": retake})]})
    one = BoardClient()
    tv.TalkVideoEngine(root, one, FakeRunner()).storyboard(changed, tts, bible, P, root / "ep_002")
    assert len(one.graphs) == 1  # only the shot that asked for a new take


def test_storyboarded_render_starts_every_shot_from_its_own_picture(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts, root, _ = setup
    client = BoardClient()
    plan = tv.TalkVideoEngine(root, client, FakeRunner()).render(script, tts, bible, P, root / "ep_002" / "tmp" / "i2v")
    segments = tv.plan_segments(script, tts.timeline, P).segments
    assert len(plan.shots) == len(segments)
    graphs = [list(g.values()) for g in client.graphs]
    assert not any(n["class_type"] == "WanPhantomSubjectToVideo" for g in graphs for n in g)  # no shared group stage
    for shot, segment in zip(plan.shots, segments, strict=True):
        continues = (
            segment.index > 0
            and segments[segment.index - 1].speaker == segment.speaker
            and (sb.shots_for(segments)[segment.index - 1] == sb.shots_for(segments)[segment.index])
            and not segment.beat
        )
        assert shot.image.endswith("_last.png") == bool(continues)
    talk = [g for g in graphs if any(n["class_type"] == "WanInfiniteTalkToVideo" for n in g)]
    silent = [g for g in graphs if any(n["class_type"] == "WanImageToVideo" for n in g)]
    off_screen = [
        s for s, c in zip(segments, sb.shots_for(segments), strict=True) if s.speaker and s.speaker not in c.characters
    ]
    assert len(silent) >= len([s for s in segments if s.speaker is None]) + len(off_screen) > 0
    assert len(talk) + len(silent) == len(segments)
    modes = {
        (any(n["class_type"] == "LoadImageMask" for n in g), n["inputs"]["mode"])
        for g in talk
        for n in g
        if n["class_type"] == "WanInfiniteTalkToVideo"
    }
    assert modes == {(False, "single_speaker"), (True, "two_speakers")}  # a solo shot never gets an empty mask
    prompts = [n["inputs"]["text"] for g in talk + silent for n in g if n["class_type"] == "CLIPTextEncode"]
    assert not any("sitcom" in p.lower() for p in prompts)


def test_missing_reference_art_stops_before_the_gpu(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts, root, _ = setup
    (root / tv.master_path("ba_tam")).unlink()
    client = BoardClient()
    with pytest.raises(tv.TalkVideoError, match="missing asset"):
        tv.TalkVideoEngine(root, client, FakeRunner()).render(script, tts, bible, P, root / "w")
    assert client.graphs == []
