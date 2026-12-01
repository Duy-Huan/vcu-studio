import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from vcu_studio.config import StudioConfig
from vcu_studio.core.html_parser import parse_proposal
from vcu_studio.core.runner import CommandError
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.core.vram_guard import NullProbe, VramGuard
from vcu_studio.engines import lipsync_engine, video_editor
from vcu_studio.engines.pipeline import Pipeline, PipelineDeps, PipelineError, make_deps
from vcu_studio.engines.shot_director import Shot, ShotPlan
from vcu_studio.engines.storyboard import Storyboard
from vcu_studio.engines.talk_video import TalkVideoEngine
from vcu_studio.engines.tts_engine import ToneTtsBackend


class FakeRunner:
    def __init__(self, duration: str = "72.5", nvenc_ok: bool = True) -> None:
        self.cmds: list[list[str]] = []
        self.duration, self.nvenc_ok = duration, nvenc_ok

    def run(self, cmd: list[str]) -> str:
        self.cmds.append(cmd)
        if cmd[0] == "ffprobe":
            return self.duration
        if "h264_nvenc" in cmd and not self.nvenc_ok:
            raise CommandError("no nvenc")
        if "-af" in cmd:
            shutil.copyfile(cmd[cmd.index("-i") + 1], cmd[-1])
        elif cmd[0] == "ffmpeg" and "-f" not in cmd[1:3]:
            Path(cmd[-1]).write_bytes(b"x")
        return ""


@pytest.fixture
def bible(proposal_html: str):  # type: ignore[no-untyped-def]
    return parse_proposal(proposal_html, universe_name="U", village_name="V", channel_name="C")[0]


@pytest.fixture
def script(sample_script: dict[str, Any]) -> EpisodeScript:
    return EpisodeScript.model_validate(sample_script)


@pytest.fixture
def assets(root: Path, bible) -> Path:  # type: ignore[no-untyped-def]
    for loc in bible.locations:
        (root / loc.scene_image).parent.mkdir(parents=True, exist_ok=True)
        (root / loc.scene_image).write_bytes(b"png")
    return root


def pipe(  # type: ignore[no-untyped-def]
    root: Path, bible, runner: FakeRunner, prefer_gpu: bool = False, season: str = "summer", month: int = 7
) -> Pipeline:
    cfg = StudioConfig(season=season)  # type: ignore[arg-type]
    deps = PipelineDeps(
        runner=runner,
        tts=ToneTtsBackend(2.9),
        lipsync=lipsync_engine.StaticZoomBackend(),
        aligner=video_editor.PassthroughAligner(),
        guard=VramGuard(NullProbe(), lambda: None),
        prefer_gpu=prefer_gpu,
        fast=True,
        fps=10,
        month=month,
    )
    return Pipeline(root, cfg, bible, deps)


def test_render_runs_all_stages(assets: Path, bible, script, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    runner = FakeRunner()
    res = pipe(assets, bible, runner).render(script, tmp_path / "ep_001", 1)
    assert res.video.name == "ep_001_final.mp4" and res.duration_sec == 72.5 and res.encoder == "libx264"
    assert [e for e in res.stages if e.startswith("enter")] == [
        "enter:tts",
        "enter:lipsync",
        "enter:whisper",
        "enter:encode",
    ]
    joined = [" ".join(c) for c in runner.cmds]
    assert sum("zoompan" in j for j in joined) >= 9 and any("concat" in j for j in joined)
    assert any("loudnorm=I=-14" in j for j in joined) and any(
        "subtitles=" in j and "vignette=PI/5" in j for j in joined
    )
    report = json.loads((tmp_path / "ep_001/render_report.json").read_text())
    assert report["duration_sec"] == 72.5
    assert (tmp_path / "ep_001/tmp/subtitles.ass").exists()


def test_final_grade_follows_huong_tra_season(assets: Path, bible, script, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    def final_cmd(season: str, month: int) -> str:
        runner = FakeRunner()
        pipe(assets, bible, runner, season=season, month=month).render(script, tmp_path / f"{season}{month}", 1)
        return next(" ".join(c) for c in runner.cmds if any("subtitles=" in a for a in c))

    assert video_editor.grade_for_season("winter") in final_cmd("winter", 7)
    assert video_editor.grade_for_season("spring_bloom") in final_cmd("auto", 4)
    assert video_editor.grade_for_season("winter") in final_cmd("auto", 12)


def test_gate_deletes_video_under_one_minute(assets: Path, bible, script, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(video_editor.DurationGateError) as ei:
        pipe(assets, bible, FakeRunner(duration="59.0")).render(script, tmp_path / "ep_001", 1)
    assert ei.value.code == "DURATION_TOO_SHORT" and not (tmp_path / "ep_001/ep_001_final.mp4").exists()


def test_missing_scene_asset(root: Path, bible, script, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(PipelineError, match="missing asset"):
        pipe(root, bible, FakeRunner()).render(script, tmp_path / "ep_001", 1)


def test_nvenc_fallback(assets: Path, bible, script, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    res = pipe(assets, bible, FakeRunner(nvenc_ok=False), prefer_gpu=True).render(script, tmp_path / "e", 2)
    assert res.encoder == "libx264"
    res = pipe(assets, bible, FakeRunner(nvenc_ok=True), prefer_gpu=True).render(script, tmp_path / "e2", 3)
    assert res.encoder == "h264_nvenc"


def test_no_ambient_loops_even_when_the_sound_files_exist(assets: Path, bible, script, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    sfx = assets / "assets" / "sfx"
    sfx.mkdir(parents=True)
    for n in ("ambient_bamboo_wind", "ambient_garden_birds", "foley_tea_pour", "bgm"):
        (sfx / f"{n}.wav").write_bytes(b"w")
    runner = FakeRunner()
    pipe(assets, bible, runner).render(script, tmp_path / "ep_001", 1)
    mix = next(" ".join(c) for c in runner.cmds if any("amix" in a for a in c))
    assert (
        "bgm.wav" in mix and "bamboo_wind.wav" not in mix and "garden_birds.wav" not in mix and "anoisesrc" not in mix
    )
    assert "foley_tea_pour" not in mix  # nobody pours tea in this script


def test_lip_clips_are_used(assets: Path, bible, script, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    runner = FakeRunner()
    p = pipe(assets, bible, runner)
    p.deps.lipsync = lipsync_engine.CommandLipsync("liveportrait", runner, tmp_path)
    p.render(script, tmp_path / "ep_001", 1)
    assert any(
        c[0] == "ffmpeg" and "-t" in c and any(a.endswith(".mp4") and "lip_" in a for a in c) for c in runner.cmds
    )


def test_stage_by_stage(assets: Path, bible, script, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    p = pipe(assets, bible, FakeRunner())
    out = tmp_path / "ep_001"
    with pytest.raises(PipelineError, match="tts"):
        p.stage_edit(script, out, 1)
    with pytest.raises(PipelineError, match="tts"):
        p.stage_lipsync(script, out)
    tts = p.stage_tts(script, out)
    assert (out / "tmp/tts.json").exists() and tts.total_sec > 61
    res = p.stage_edit(script, out, 1)  # lipsync.json absent -> static zoom
    assert res.video.name == "ep_001_final.mp4"
    assert p.stage_lipsync(script, out) == {} and (out / "tmp/lipsync.json").exists()
    assert p.stage_edit(script, out, 1).duration_sec == 72.5


def test_make_deps(root: Path) -> None:
    cfg = StudioConfig()
    dry = make_deps(cfg, root, FakeRunner(), dry_run=True)
    assert isinstance(dry.tts, ToneTtsBackend) and dry.fast and not dry.prefer_gpu
    real = make_deps(cfg, root, FakeRunner(), dry_run=False)
    assert real.prefer_gpu and real.fps == 30 and not isinstance(real.tts, ToneTtsBackend)
    assert 1 <= real.month <= 12


class FakeVideo:
    """Stands in for the ComfyUI talking-video engine."""

    def __init__(self) -> None:
        self.calls = 0

    def render(self, script, tts, bible, policy, work):  # type: ignore[no-untyped-def]
        self.calls += 1
        shot = Shot(
            index=0, start=0.0, end=tts.total_sec, shot_type="ensemble", image="g.png", focus=(0.5, 0.5),
            zoom_from=1.0, zoom_to=1.0, speaker=None, layer="hook", lip_clip="talk_000.mp4",
        )  # fmt: skip
        return ShotPlan(shots=[shot], total_sec=tts.total_sec, extended_sec=0.0)


def test_talking_video_replaces_stills(root: Path, bible, script, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    runner = FakeRunner()
    p = pipe(root, bible, runner)  # no scene art needed: the video tier already produced every frame
    p.deps.video = FakeVideo()
    out = tmp_path / "ep_001"
    p.stage_tts(script, out)
    with pytest.raises(PipelineError, match="video clips"):
        p.stage_edit(script, out, 1)
    res = p.render(script, out, 1)
    assert "enter:i2v" in res.stages and "enter:lipsync" not in res.stages
    joined = [" ".join(c) for c in runner.cmds]
    assert any("talk_000.mp4" in j for j in joined) and not any("zoompan" in j for j in joined)


def test_real_renders_use_the_video_engine_by_default(root: Path) -> None:
    assert make_deps(StudioConfig(), root, FakeRunner(), dry_run=True).video is None
    assert isinstance(make_deps(StudioConfig(), root, FakeRunner(), dry_run=False).video, TalkVideoEngine)
    still = StudioConfig(video_engine="kenburns")
    assert make_deps(still, root, FakeRunner(), dry_run=False).video is None


def test_online_tts_needs_no_gpu_memory(root: Path) -> None:
    """ComfyUI keeps models loaded between jobs; edge-tts must not be refused for lack of VRAM."""
    online = make_deps(StudioConfig(tts_engine="edge_tts"), root, FakeRunner(), dry_run=False)
    assert online.guard.requirements["tts"] == 0 and online.guard.requirements["whisper"] > 0
    local = make_deps(StudioConfig(tts_engine="f5_tts"), root, FakeRunner(), dry_run=False)
    assert local.guard.requirements["tts"] >= 4000


def test_storyboard_stage_reuses_the_voice_over(root: Path, bible, script, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    p = pipe(root, bible, FakeRunner())
    with pytest.raises(PipelineError, match="video engine"):
        p.stage_storyboard(script, tmp_path / "ep_002")  # dry runs have no picture model
    seen: list[Path] = []

    class Board(FakeVideo):
        def storyboard(self, script, tts, bible, policy, work):  # type: ignore[no-untyped-def]
            seen.append(work)
            return Storyboard(frames=[], sheet=work / "storyboard.png")

    p.deps.video = Board()
    out = tmp_path / "ep_002"
    first = p.stage_storyboard(script, out)
    stamp = (out / "tmp/tts.json").stat().st_mtime_ns
    p.stage_storyboard(script, out)
    assert first.sheet == out / "storyboard.png" and seen == [out, out]
    assert (out / "tmp/tts.json").stat().st_mtime_ns == stamp  # same voices as the render will use
