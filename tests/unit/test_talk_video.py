import json
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from vcu_studio.core.duration_policy import DurationError, DurationPolicy
from vcu_studio.core.html_parser import parse_proposal
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines import talk_video as tv
from vcu_studio.engines.image_gen import SCENE_PROMPTS, appearance_of
from vcu_studio.engines.tts_engine import TimelineEntry, ToneTtsBackend, synthesize_script

P = DurationPolicy()


class FakeClient:
    def __init__(self, fail: int = 0, payload: bytes | None = None) -> None:
        self.uploads: list[str] = []
        self.graphs: list[dict[str, Any]] = []
        self.fail, self.freed = fail, 0
        self.payload = payload if payload is not None else b"v" * tv.MIN_CLIP_BYTES

    def upload(self, path: Path, name: str) -> str:
        assert path.exists()
        self.uploads.append(name)
        return name

    def run(self, workflow: dict[str, Any]) -> bytes:
        self.graphs.append(workflow)
        if self.fail:
            self.fail -= 1
            raise tv.ComfyError("out of memory")
        return self.payload

    def free(self) -> None:
        self.freed += 1


class FakeRunner:
    def __init__(self, blank: bool = False) -> None:
        self.cmds: list[list[str]] = []
        self.blank = blank

    def run(self, cmd: list[str]) -> str:
        self.cmds.append(cmd)
        out = Path(cmd[-1])
        if out.suffix == ".png":
            img = Image.new("RGB", (16, 16), (0, 0, 0) if self.blank else (30, 30, 30))
            if not self.blank:
                for x in range(8, 16):
                    for y in range(16):
                        img.putpixel((x, y), (220, 220, 220))
            img.save(out)
        else:
            out.write_bytes(" ".join(cmd[1:-1]).encode())
        return ""


@pytest.fixture
def setup(tmp_path: Path, proposal_html: str, sample_script: dict[str, Any]):  # type: ignore[no-untyped-def]
    bible = parse_proposal(proposal_html, universe_name="U", village_name="V", channel_name="C")[0]
    script = EpisodeScript.model_validate(sample_script)
    tts = synthesize_script(script, bible, ToneTtsBackend(2.9), tmp_path / "tts")
    return bible, script, tts


def _art(root: Path, bible, script: EpisodeScript) -> None:  # type: ignore[no-untyped-def]
    loc = next(x for x in bible.locations if x.id == script.location_id)
    paths = [loc.scene_image, *(tv.master_path(c) for c in script.characters)]
    for rel in paths:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (90, 160), "gray").save(root / rel)


def test_segments_cover_the_whole_video_without_gaps(setup) -> None:  # type: ignore[no-untyped-def]
    _, script, tts = setup
    plan = tv.plan_segments(script, tts.timeline, P)
    segs = plan.segments
    assert segs[0].start == 0.0 and segs[-1].end == pytest.approx(plan.total_sec)
    assert 61.0 < plan.total_sec <= 90.0
    for a, b in zip(segs, segs[1:], strict=False):
        assert a.end == pytest.approx(b.start)
    assert [s.index for s in segs] == list(range(len(segs)))
    assert all(s.end - s.start <= tv.MAX_SEGMENT_SEC + 1e-6 for s in segs)
    assert segs[-1].speaker is None  # the tail is the group reacting
    assert {s.speaker for s in segs if s.speaker} == {e.character_id for e in tts.timeline}


def test_segments_get_an_establishing_beat_and_split_long_turns(setup) -> None:  # type: ignore[no-untyped-def]
    _, script, _ = setup
    late = [
        TimelineEntry(index=0, layer="hook", character_id="cau_vang", text="x", start=2.0, end=22.0, wav=Path("x.wav"))
    ]
    one = script.model_copy(update={"banter": [], "twist": [], "post_credit": []})
    plan = tv.plan_segments(one, late, P)
    assert plan.segments[0].speaker is None and plan.segments[0].end == 2.0
    spoken = [s for s in plan.segments if s.speaker == "cau_vang"]
    assert len(spoken) == 3 and plan.extended_sec > 0  # 20 s turn split into <= 8 s pieces
    with pytest.raises(DurationError):
        tv.plan_segments(one, [late[0].model_copy(update={"end": 95.0})], P)


def test_chunk_lengths_are_valid_wan_lengths() -> None:
    assert tv.chunk_lengths(10) == [13]
    assert tv.chunk_lengths(81) == [81]
    for frames in (1, 82, 120, 153, 154, 200):
        chunks = tv.chunk_lengths(frames)
        assert all((n - 1) % 4 == 0 and tv.MOTION_FRAMES < n <= tv.CHUNK_FRAMES for n in chunks)
        assert chunks[0] + sum(n - tv.MOTION_FRAMES for n in chunks[1:]) >= frames


def test_speaker_boxes_follow_cast_order() -> None:
    cast = ["a", "b", "c"]
    assert tv.speaker_box(cast, "a") == (0.0, pytest.approx(1 / 3))
    assert tv.speaker_box(cast, "c") == (pytest.approx(2 / 3), 1.0)
    assert tv.speaker_box(cast, None) == (0.0, 1.0)
    assert tv.speaker_box(cast, "stranger") == (0.0, 1.0)


def test_masks_split_the_frame(tmp_path: Path) -> None:
    speaking, others = tv.write_masks(tmp_path, ["a", "b"], "b")
    m, o = Image.open(speaking), Image.open(others)
    assert m.size == (tv.WIDTH, tv.HEIGHT)
    assert m.getpixel((10, 10)) == 0 and m.getpixel((tv.WIDTH - 10, 10)) == 255
    assert o.getpixel((10, 10)) == 255 and o.getpixel((tv.WIDTH - 10, 10)) == 0


def test_talk_workflow_chains_chunks_and_keeps_one_speaker() -> None:
    wf = tv.talk_workflow(
        tv.TalkInputs(
            start_image="s.png",
            audio="a.wav",
            silence="q.wav",
            mask="m.png",
            other_mask="o.png",
            prompt="talk",
            frames=150,
            seed=7,
        ),
        tv.TalkModels(),
    )
    nodes = list(wf.values())
    talks = [n for n in nodes if n["class_type"] == "WanInfiniteTalkToVideo"]
    assert len(talks) == len(tv.chunk_lengths(150)) == 2
    first, second = talks[0]["inputs"], talks[1]["inputs"]
    assert first["mode"] == "two_speakers" and "previous_frames" not in first and "previous_frames" in second
    assert first["mode.mask_1"] != first["mode.mask_2"]
    assert wf[first["audio_encoder_output_1"][0]]["class_type"] == "AudioEncoderEncode"
    assert [n["inputs"]["seed"] for n in nodes if n["class_type"] == "KSampler"] == [7, 8]
    save = next(n for n in nodes if n["class_type"] == "SaveVideo")
    assert wf[save["inputs"]["video"][0]]["inputs"]["fps"] == tv.FPS


def test_silent_workflow_uses_wan_i2v_without_empty_masks() -> None:
    wf = tv.silent_workflow("s.png", "action beat", 75, 11, tv.TalkModels())
    nodes = list(wf.values())
    i2v = next(n for n in nodes if n["class_type"] == "WanImageToVideo")
    assert i2v["inputs"]["length"] == 77 and (i2v["inputs"]["length"] - 1) % 4 == 0
    assert not any(n["class_type"] == "WanInfiniteTalkToVideo" for n in nodes)
    assert not any(n["class_type"] == "LoadImageMask" for n in nodes)
    assert next(n for n in nodes if n["class_type"] == "KSampler")["inputs"]["seed"] == 11
    save = next(n for n in nodes if n["class_type"] == "SaveVideo")
    assert wf[save["inputs"]["video"][0]]["inputs"]["fps"] == tv.FPS


def test_cast_workflow_puts_every_reference_in_one_shot() -> None:
    wf = tv.cast_workflow(["a.png", "b.png", "bg.png"], "sitcom", 5, tv.CastModels())
    nodes = list(wf.values())
    assert sum(n["class_type"] == "LoadImage" for n in nodes) == 3
    assert sum(n["class_type"] == "ImageBatch" for n in nodes) == 2
    assert any(n["class_type"] == "WanPhantomSubjectToVideo" for n in nodes)
    assert any(n["class_type"] == "SaveVideo" for n in nodes)
    # identity comes from Phantom's separate image guidance, which the 6-step distilled LoRA throws away
    guider = next(n for n in nodes if n["class_type"] == "DualCFGGuider")["inputs"]
    assert guider["cfg_cond2_negative"] == tv.CAST_IMAGE_CFG > 1 and guider["cfg_conds"] == tv.CAST_TEXT_CFG
    assert not any(n["class_type"] == "LoraLoaderModelOnly" for n in nodes)
    assert next(n for n in nodes if n["class_type"] == "BasicScheduler")["inputs"]["steps"] == tv.CAST_STEPS
    assert next(n for n in nodes if n["class_type"] == "RandomNoise")["inputs"]["noise_seed"] == 5


def test_cast_references(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, _ = setup
    refs = tv.cast_references(script, bible)
    assert refs[:-1] == [tv.master_path(c) for c in script.characters] and refs[-1].startswith("assets/scenes/")
    four = script.model_copy(update={"characters": ["cau_vang", "meo_muop", "ba_tam", "cu_ti"]})
    assert len(tv.cast_references(four, bible)) == 4  # no room left for the scene: it is described in the prompt
    five = script.model_copy(update={"characters": [*four.characters, "chi_dau"]})
    with pytest.raises(tv.CastTooLarge) as ei:
        tv.cast_references(five, bible)
    assert ei.value.code == "CAST_TOO_LARGE"


def test_one_outfit_for_the_whole_episode_whatever_the_shot_place(setup, tmp_path) -> None:  # type: ignore[no-untyped-def]
    bible, script, _ = setup
    for cid in script.characters:
        picture = tmp_path / "assets" / "wardrobe" / "outfits" / cid / "work.png"
        picture.parent.mkdir(parents=True)
        picture.write_bytes(b"x")
    whole = script.model_copy(
        update={"location_id": "phong_thanh_tra_kin"}
    )  # an inspection place: everyone in work clothes
    shot = script.model_copy(update={"characters": script.characters[:1]})  # one shot, framed in another place
    alone = tv.cast_references(shot, bible, root=tmp_path, episode=5)
    assert alone[0] == tv.master_path(script.characters[0])  # decided per shot, the same person would change clothes
    same = tv.cast_references(shot, bible, root=tmp_path, episode=5, wardrobe_script=whole)
    assert same[0] == f"assets/wardrobe/outfits/{script.characters[0]}/work.png"


def test_prompts_describe_gestures_for_the_whole_group(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts = setup
    segs = tv.plan_segments(script, tts.timeline, P).segments
    talking = next(s for s in segs if s.speaker)
    prompt = tv.talk_prompt(talking.model_copy(update={"action": "đập bàn đứng dậy"}), script, bible)
    assert "đập bàn đứng dậy" in prompt and "listen" in prompt and "stays in frame" in prompt
    assert "nobody speaks" in tv.talk_prompt(segs[-1], script, bible)


def test_cast_prompt_is_english_and_seats_each_character(setup) -> None:  # type: ignore[no-untyped-def]
    """The video model follows English far better than Vietnamese; mixed-up outfits came from vague text."""
    bible, script, _ = setup
    by_id = {c.id: c for c in bible.characters}
    prompt = tv.cast_prompt(script, bible)
    seats = [prompt.index(appearance_of(by_id[c])) for c in script.characters]
    assert seats == sorted(seats)  # described left to right, in cast order (the speaker masks rely on it)
    assert all(word in prompt for word in ("On the left", "In the middle", "On the right"))
    assert SCENE_PROMPTS[script.location_id][:60] in prompt
    # phone framing: the cast fills the picture, natural depth & dynamic poses (standing/sitting), natural colours
    assert "fill the frame" in prompt and "some standing or leaning" in prompt and "natural soft colours" in prompt
    assert "staggered" in prompt and "never lined up" in prompt
    two = script.model_copy(update={"characters": script.characters[:2]})
    assert "In the middle" not in tv.cast_prompt(two, bible)


def test_engine_renders_each_segment_and_chains_frames(setup, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts = setup
    _art(tmp_path, bible, script)
    client, runner = FakeClient(), FakeRunner()
    engine = tv.TalkVideoEngine(tmp_path, client, runner)
    plan = engine.render(script, tts, bible, P, tmp_path / "work")
    assert len(plan.shots) == len(tv.plan_segments(script, tts.timeline, P).segments)
    assert all(s.shot_type == "ensemble" and s.lip_clip and Path(s.lip_clip).exists() for s in plan.shots)
    assert len(client.graphs) == len(plan.shots) + 1 and client.freed == 1  # +1: the group clip from the assets
    resets = [u for u in client.uploads if u.endswith("group.png")]
    acts = {s.layer for s in plan.shots}
    assert len(resets) == len(acts)  # each act restarts from the clean group frame, then chains last frames
    # a second run reuses finished clips: nothing is sent to the GPU again
    again = tv.TalkVideoEngine(tmp_path, FakeClient(fail=99), FakeRunner())
    assert again.render(script, tts, bible, P, tmp_path / "work").shots == plan.shots


def test_engine_retries_then_fails_loudly(setup, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts = setup
    _art(tmp_path, bible, script)
    client = FakeClient(fail=2)
    tv.TalkVideoEngine(tmp_path, client, FakeRunner()).render(script, tts, bible, P, tmp_path / "ok")
    seeds = [
        n["inputs"]["noise_seed"] for g in client.graphs[:3] for n in g.values() if n["class_type"] == "RandomNoise"
    ]
    assert len(set(seeds)) == 3
    broken = FakeClient(fail=99)
    with pytest.raises(tv.TalkVideoError) as ei:
        tv.TalkVideoEngine(tmp_path, broken, FakeRunner()).render(script, tts, bible, P, tmp_path / "bad")
    assert ei.value.code == "I2V_FAILED" and len(broken.graphs) == tv.ATTEMPTS and broken.freed == 1


def test_engine_requires_the_locked_masters(setup, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts = setup
    with pytest.raises(tv.TalkVideoError, match="missing asset"):
        tv.TalkVideoEngine(tmp_path, FakeClient(), FakeRunner()).render(script, tts, bible, P, tmp_path / "w")


class FakeHttp:
    def __init__(self, history: list[dict[str, Any]], prompt_id: str | None = "p1") -> None:
        self.history, self.prompt_id = history, prompt_id
        self.posts: list[str] = []

    def post_json(self, url: str, payload: dict[str, Any]) -> dict[str, Any]:
        return {"prompt_id": self.prompt_id} if self.prompt_id else {}

    def get_json(self, url: str) -> dict[str, Any]:
        return self.history.pop(0) if self.history else {}

    def get_bytes(self, url: str, params: dict[str, str]) -> bytes:
        return params["filename"].encode()

    def post_file(self, url: str, filename: str, data: bytes) -> dict[str, Any]:
        return {"name": filename, "subfolder": "sub" if filename.endswith("b.png") else ""}

    def post_empty(self, url: str, payload: dict[str, Any]) -> None:
        self.posts.append(url)


def _done(status: str = "success", outputs: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"p1": {"status": {"status_str": status, "messages": []}, "outputs": outputs or {}}}


def test_comfy_client(tmp_path: Path) -> None:
    video = {"9": {"images": [{"filename": "v.mp4", "subfolder": "", "type": "output"}]}}
    image = {"9": {"images": [{"filename": "stage.png", "subfolder": "", "type": "output"}]}}
    http = FakeHttp([{}, _done(outputs=video), _done(outputs=image)])
    client = tv.ComfyVideoClient("http://x/", http, sleep=lambda _s: None)
    assert client.run({}) == b"v.mp4"
    assert client.run({}) == b"stage.png"
    (tmp_path / "a.png").write_bytes(b"1")
    assert client.upload(tmp_path / "a.png", "a.png") == "a.png"
    assert client.upload(tmp_path / "a.png", "b.png") == "sub/b.png"
    client.free()
    assert http.posts == ["http://x/free"]


@pytest.mark.parametrize(
    ("http", "message"),
    [
        (FakeHttp([], prompt_id=None), "prompt_id"),
        (FakeHttp([]), "timeout"),
        (FakeHttp([_done("error")]), "failed"),
        (FakeHttp([_done()]), "no video"),
    ],
)
def test_comfy_client_errors(http: FakeHttp, message: str) -> None:
    client = tv.ComfyVideoClient("http://x", http, sleep=lambda _s: None, max_polls=2)
    with pytest.raises(tv.ComfyError, match=message):
        client.run({})


def test_only_the_speaker_moves_their_mouth_and_listeners_react_differently(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts = setup
    by_id = {c.id: c for c in bible.characters}
    segs = [s for s in tv.plan_segments(script, tts.timeline, P).segments if s.speaker]
    prompt = tv.talk_prompt(segs[0], script, bible)
    listeners = [c for c in script.characters if c != segs[0].speaker]
    reactions = []
    for cid in listeners:
        line = next(x for x in prompt.split(". ") if x.startswith(f"The {appearance_of(by_id[cid])} listens"))
        assert "mouth closed" in line
        reactions.append(line.split("listens with mouth closed and ")[1])
    assert len(set(reactions)) == len(listeners)  # never the same face twice in one shot
    assert tv.listener_reactions(segs[0], 2) != tv.listener_reactions(segs[1], 2)  # and they vary turn to turn
    assert "Only the" in prompt


def test_male_and_female_characters_get_different_voices(setup) -> None:  # type: ignore[no-untyped-def]
    bible, _, _ = setup
    female = {"ba_tam", "be_na", "chi_dau"}
    for c in bible.characters:
        expected = "vi-VN-HoaiMyNeural" if c.id in female else "vi-VN-NamMinhNeural"
        assert c.voice.edge_voice == expected, c.id


def test_group_stage_is_a_shared_asset_rendered_only_once(setup, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """Same cast at the same place (and camera) in a later episode reuses the stage: only the talking is rendered."""
    bible, script, tts = setup
    _art(tmp_path, bible, script)
    first = FakeClient()
    tv.TalkVideoEngine(tmp_path, first, FakeRunner()).render(script, tts, bible, P, tmp_path / "ep_001")
    stages = list((tmp_path / "assets" / "stages" / script.location_id).glob("group_*.mp4"))
    assert len(stages) == 1
    later = FakeClient()
    tv.TalkVideoEngine(tmp_path, later, FakeRunner()).render(script, tts, bible, P, tmp_path / "ep_002")
    assert len(later.graphs) == len(first.graphs) - 1
    assert not any(n["class_type"] == "WanPhantomSubjectToVideo" for g in later.graphs for n in g.values())


def test_a_human_approved_stage_is_used_as_is(setup, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """The director approves a stage picture once; no model run may replace it, whatever the prompts become."""
    bible, script, tts = setup
    _art(tmp_path, bible, script)
    approved = tmp_path / tv.approved_stage_path(script.location_id, script.characters, None)
    assert approved.name == "-".join(script.characters) + ".png"
    assert tv.approved_stage_path("x", ["a", "b"], "reverse").endswith("a-b@reverse.png")
    approved.parent.mkdir(parents=True)
    Image.new("RGB", (tv.WIDTH, tv.HEIGHT), "blue").save(approved)
    client = FakeClient()
    plan = tv.TalkVideoEngine(tmp_path, client, FakeRunner()).render(script, tts, bible, P, tmp_path / "w")
    assert plan.shots[0].image == str(approved)
    assert not any(n["class_type"] == "WanPhantomSubjectToVideo" for g in client.graphs for n in g.values())


def test_cast_clip_uses_the_settings_that_kept_every_identity() -> None:
    # 20 steps / 5.0 / 3.5 lost a character and turned another into a human (2026-11-29)
    assert (tv.CAST_STEPS, tv.CAST_TEXT_CFG, tv.CAST_IMAGE_CFG) == (30, 7.5, 5.0)


def test_verify_segment_clip_rejects_tiny_and_blank_frames(tmp_path: Path) -> None:
    tiny, big = tmp_path / "tiny.mp4", tmp_path / "big.mp4"
    tiny.write_bytes(b"x" * 100)
    big.write_bytes(b"x" * tv.MIN_CLIP_BYTES)
    black, gray, good = tmp_path / "black.png", tmp_path / "gray.png", tmp_path / "good.png"
    Image.new("RGB", (16, 16), (0, 0, 0)).save(black)
    Image.new("RGB", (16, 16), (120, 120, 120)).save(gray)
    img = Image.new("RGB", (16, 16), (20, 20, 20))
    for x in range(8, 16):
        for y in range(16):
            img.putpixel((x, y), (220, 220, 220))
    img.save(good)
    assert "too small" in (tv.verify_segment_clip(tiny, good) or "")
    assert "blank" in (tv.verify_segment_clip(big, black) or "")
    assert "blank" in (tv.verify_segment_clip(big, gray) or "")
    assert tv.verify_segment_clip(big, good) is None


def test_engine_rejects_blank_clips_and_rerenders_corrupt_cache(setup, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts = setup
    _art(tmp_path, bible, script)
    # 1. All-black frames trigger retries and fail loudly instead of entering the final video
    client = FakeClient()
    with pytest.raises(tv.TalkVideoError, match="blank frame"):
        tv.TalkVideoEngine(tmp_path, client, FakeRunner(blank=True)).render(script, tts, bible, P, tmp_path / "blank")
    # 2. A corrupt cached clip (too small) is ignored and re-rendered cleanly
    work = tmp_path / "cache"
    first = FakeClient()
    plan = tv.TalkVideoEngine(tmp_path, first, FakeRunner()).render(script, tts, bible, P, work)
    # corrupt one spoken clip and one silent tail clip
    spoken_clip = next(Path(s.lip_clip) for s in plan.shots if s.speaker and s.lip_clip)
    silent_clip = next(Path(s.lip_clip) for s in plan.shots if s.speaker is None and s.lip_clip)
    spoken_clip.write_bytes(b"corrupt")
    silent_clip.write_bytes(b"corrupt")
    rerun = FakeClient()
    tv.TalkVideoEngine(tmp_path, rerun, FakeRunner()).render(script, tts, bible, P, work)
    assert len(rerun.graphs) == 2
    assert any(any(n["class_type"] == "WanImageToVideo" for n in g.values()) for g in rerun.graphs)


def test_spoken_line_can_switch_camera_angle_and_prompts_allow_dynamic_movement(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts = setup
    angled = script.model_copy(
        update={"twist": [script.twist[0].model_copy(update={"angle": "reverse"}), *script.twist[1:]]}
    )
    segs = tv.plan_segments(angled, tts.timeline, P).segments
    twist_seg = next(s for s in segs if s.layer == "twist" and s.speaker)
    assert twist_seg.angle == "reverse"
    assert "stand up, lean in" in tv.talk_prompt(twist_seg, angled, bible)


def test_stage_angle_workflow_and_prompt_project_master_into_3d_angle(setup) -> None:  # type: ignore[no-untyped-def]
    bible, script, _ = setup
    prompt = tv.stage_angle_prompt(script, bible, "side_left")
    assert "<sks> left side view" in prompt and "image1" in prompt and "image2" in prompt
    assert "3D relative positions" in prompt
    wf = tv.stage_angle_workflow("master.png", "side_left.png", prompt, 42, tv.CameraModels())
    nodes = list(wf.values())
    assert sum(n["class_type"] == "LoadImage" for n in nodes) == 2
    assert sum(n["class_type"] == "LoraLoaderModelOnly" for n in nodes) == 2
    encodes = [n for n in nodes if n["class_type"] == "TextEncodeQwenImageEditPlus"]
    assert len(encodes) == 2 and all("image1" in e["inputs"] and "image2" in e["inputs"] for e in encodes)
    assert next(n for n in nodes if n["class_type"] == "KSampler")["inputs"]["seed"] == 42
    assert any(n["class_type"] == "SaveImage" for n in nodes)


def test_talk_workflow_solo_speaker_uses_single_mode_without_masks() -> None:
    # one character in the shot: an all-black "others" mask renders a fully black clip
    wf = tv.talk_workflow(
        tv.TalkInputs(start_image="s.png", audio="a.wav", prompt="talk", frames=150, seed=7),
        tv.TalkModels(),
    )
    talks = [n["inputs"] for n in wf.values() if n["class_type"] == "WanInfiniteTalkToVideo"]
    assert [t["mode"] for t in talks] == ["single_speaker"] * 2
    assert not any(key.startswith("mode.") for t in talks for key in t)
    assert [n["class_type"] for n in wf.values()].count("AudioEncoderEncode") == 1
    assert not [n for n in wf.values() if n["class_type"] == "LoadImageMask"]


def test_same_qc_failure_twice_stops_early_and_is_logged_at_once(setup, tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts = setup
    _art(tmp_path, bible, script)
    client = FakeClient(payload=b"tiny")
    with pytest.raises(tv.TalkVideoError, match="same failure twice"):
        tv.TalkVideoEngine(tmp_path, client, FakeRunner()).render(script, tts, bible, P, tmp_path / "w")
    video = [g for g in client.graphs if any(n["class_type"] == "WanInfiniteTalkToVideo" for n in g.values())]
    assert len(video) == 2  # a deterministic failure must not burn a third GPU run
    log = [json.loads(line) for line in next(tmp_path.rglob("render_status.jsonl")).read_text().splitlines()]
    assert [e["attempt"] for e in log] == [1, 2] and all("clip too small" in e["problem"] for e in log)
    assert "rejected" in capsys.readouterr().err


def test_comfy_errors_are_logged_and_still_get_every_attempt(setup, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts = setup
    _art(tmp_path, bible, script)
    broken = FakeClient(fail=99)
    with pytest.raises(tv.TalkVideoError, match="failed 3 times"):
        tv.TalkVideoEngine(tmp_path, broken, FakeRunner()).render(script, tts, bible, P, tmp_path / "w")
    log = next(tmp_path.rglob("render_status.jsonl")).read_text().splitlines()
    assert len(log) == tv.ATTEMPTS == len(broken.graphs)


class MidBlackRunner(FakeRunner):
    """The last frame looks fine but a frame in the middle of the clip is black."""

    def run(self, cmd: list[str]) -> str:
        if cmd[-1].endswith("%03d.png"):
            self.cmds.append(cmd)
            Image.new("RGB", (16, 16)).save(cmd[-1] % 1)
            return ""
        return super().run(cmd)


def test_engine_rejects_a_clip_that_is_black_in_the_middle(setup, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    bible, script, tts = setup
    _art(tmp_path, bible, script)
    with pytest.raises(tv.TalkVideoError, match="blank frame"):
        tv.TalkVideoEngine(tmp_path, FakeClient(), MidBlackRunner()).render(script, tts, bible, P, tmp_path / "w")
