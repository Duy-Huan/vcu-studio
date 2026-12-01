"""Local video factory pipeline: TTS -> lip-sync -> alignment -> edit/encode -> 61s gate."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel

from vcu_studio.config import StudioConfig, load_config
from vcu_studio.core.duration_policy import DurationPolicy
from vcu_studio.core.lore_manager import LoreManager
from vcu_studio.core.models import WorldBible
from vcu_studio.core.runner import Runner
from vcu_studio.core.script_models import DialogueLine, EpisodeScript
from vcu_studio.core.voice_profiles import load_profiles, timbre_filter
from vcu_studio.core.vram_guard import STAGE_MB, NullProbe, NvmlProbe, VramGuard, default_release
from vcu_studio.engines import lipsync_engine, sfx_synth, tts_engine, video_editor
from vcu_studio.engines.image_gen import HttpxClient, resolve_season
from vcu_studio.engines.lipsync_engine import LipsyncBackend
from vcu_studio.engines.script_builder import validate_script
from vcu_studio.engines.shot_director import ShotPlan, plan_shots
from vcu_studio.engines.storyboard import Storyboard
from vcu_studio.engines.talk_video import ComfyVideoClient, TalkVideoEngine
from vcu_studio.engines.text_normalizer import load_pronunciations
from vcu_studio.engines.tts_engine import TtsBackend, TtsResult
from vcu_studio.engines.video_editor import Aligner, DurationGateError, EncoderChoice

THIRD_PARTY = Path("/opt/third_party")


class PipelineError(Exception):
    pass


class VideoTier(Protocol):
    # fmt: off
    def render(self, script: EpisodeScript, tts: TtsResult, bible: WorldBible, policy: DurationPolicy, work: Path) -> ShotPlan: ...
    def storyboard(self, script: EpisodeScript, tts: TtsResult, bible: WorldBible, policy: DurationPolicy, work: Path) -> Storyboard: ...
    # fmt: on


@dataclass
class PipelineDeps:
    runner: Runner
    tts: TtsBackend
    lipsync: LipsyncBackend
    aligner: Aligner
    guard: VramGuard
    prefer_gpu: bool
    fast: bool
    fps: int
    month: int = field(default_factory=lambda: datetime.now().month)  # picks the Hương Trà season grade
    video: VideoTier | None = None  # talking-video tier; None = Ken Burns + head-only lip-sync (dry runs)


class RenderResult(BaseModel):
    video: Path
    duration_sec: float
    encoder: str
    extended_sec: float
    stages: list[str]


def make_deps(cfg: StudioConfig, root: Path, runner: Runner, dry_run: bool) -> PipelineDeps:
    return PipelineDeps(
        runner=runner,
        tts=tts_engine.make_tts(
            cfg.tts_engine, root, runner, dry_run=dry_run, words_per_sec=cfg.duration.words_per_sec
        ),
        lipsync=lipsync_engine.StaticZoomBackend()
        if dry_run
        else lipsync_engine.make_lipsync(cfg.lipsync_engine, runner, THIRD_PARTY),
        aligner=video_editor.PassthroughAligner() if dry_run else video_editor.WhisperAligner(),
        # edge-tts is an online service: it needs no VRAM, even while ComfyUI keeps its models loaded.
        guard=VramGuard(
            NullProbe() if dry_run else NvmlProbe(),
            default_release(),
            {**STAGE_MB, "tts": 0} if cfg.tts_engine == "edge_tts" else STAGE_MB,
        ),
        prefer_gpu=not dry_run,
        fast=dry_run,
        fps=12 if dry_run else 30,
        video=None
        if dry_run or cfg.video_engine == "kenburns"
        else TalkVideoEngine(root, ComfyVideoClient(cfg.comfyui_url, HttpxClient()), runner),
    )


class Pipeline:
    def __init__(self, root: Path, cfg: StudioConfig, bible: WorldBible, deps: PipelineDeps) -> None:
        self.root, self.cfg, self.bible, self.deps = root, cfg, bible, deps

    # ---------------------------------------------------------------- stages
    def stage_tts(self, script: EpisodeScript, out_dir: Path) -> TtsResult:
        work = out_dir / "tmp"

        profiles = load_profiles(self.root)

        def vocal_post(path: Path, line: DialogueLine) -> None:
            chain = video_editor.build_vocal_filter_chain(
                line.character_id, script.location_id, line.emotion, line.vocal_fx
            )
            profile = profiles.profiles.get(line.character_id)
            timbre = timbre_filter(profile.timbre if profile else 1.0, tts_engine.SAMPLE_RATE)
            chain = f"{timbre},{chain}" if timbre else chain
            processed = path.with_suffix(".fx.wav")
            self.deps.runner.run(video_editor.build_vocal_cmd(path, processed, chain))
            os.replace(processed, path)

        with self.deps.guard.stage("tts"):
            result = tts_engine.synthesize_script(
                script,
                self.bible,
                self.deps.tts,
                work,
                root=self.root,
                profiles=profiles,
                pron=load_pronunciations(self.root),
                post=vocal_post,
            )
        (work / "tts.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
        return result

    def _load_tts(self, out_dir: Path) -> TtsResult:
        path = out_dir / "tmp" / "tts.json"
        if not path.exists():
            raise PipelineError("tts stage has not run (missing tmp/tts.json)")
        return TtsResult.model_validate_json(path.read_text(encoding="utf-8"))

    def stage_storyboard(self, script: EpisodeScript, out_dir: Path) -> Storyboard:
        """Opening picture of every shot plus a contact sheet: reviewed and approved before any video is rendered."""
        if self.deps.video is None:
            raise PipelineError("a storyboard needs the real video engine (not a dry run)")
        if not (out_dir / "tmp" / "tts.json").exists():
            self.stage_tts(script, out_dir)
        with self.deps.guard.stage("storyboard"):
            return self.deps.video.storyboard(script, self._load_tts(out_dir), self.bible, self.cfg.duration, out_dir)

    def stage_lipsync(self, script: EpisodeScript, out_dir: Path) -> dict[int, Path]:
        tts = self._load_tts(out_dir)
        work = out_dir / "tmp"
        if self.deps.video is not None:  # whole-body talking video: lips are driven in the same pass
            with self.deps.guard.stage("i2v"):
                plan = self.deps.video.render(script, tts, self.bible, self.cfg.duration, work / "i2v")
            (work / "i2v.json").write_text(plan.model_dump_json(indent=2), encoding="utf-8")
            return {s.index: Path(s.lip_clip) for s in plan.shots if s.lip_clip is not None}
        with self.deps.guard.stage("lipsync"):
            clips = lipsync_engine.animate_script(script, tts, self.bible, self.deps.lipsync, self.root, work)
        (work / "lipsync.json").write_text(json.dumps({str(k): str(v) for k, v in clips.items()}), encoding="utf-8")
        return clips

    def stage_edit(self, script: EpisodeScript, out_dir: Path, episode: int) -> RenderResult:
        tts = self._load_tts(out_dir)
        work = out_dir / "tmp"
        lip_path = work / "lipsync.json"
        raw = json.loads(lip_path.read_text(encoding="utf-8")) if lip_path.exists() else {}
        clips = {int(k): Path(v) for k, v in raw.items()}
        with self.deps.guard.stage("whisper"):
            timeline = self.deps.aligner.align(tts.dialogue_wav, tts.timeline)
        with self.deps.guard.stage("encode"):
            return self._encode(script, tts.model_copy(update={"timeline": timeline}), clips, out_dir, episode)

    def render(self, script: EpisodeScript, out_dir: Path, episode: int) -> RenderResult:
        self.stage_tts(script, out_dir)
        self.stage_lipsync(script, out_dir)
        return self.stage_edit(script, out_dir, episode)

    # ---------------------------------------------------------------- encode
    def _shot_plan(self, script: EpisodeScript, tts: TtsResult, clips: dict[int, Path], work: Path) -> ShotPlan:
        if self.deps.video is None:
            return plan_shots(
                script, tts.timeline, self.bible, self.cfg.duration, lambda p: (self.root / p).exists(), clips
            )
        path = work / "i2v.json"
        if not path.exists():  # never fall back to stills behind the user's back
            raise PipelineError("video clips are missing (run `vcu stage lipsync` to generate them)")
        return ShotPlan.model_validate_json(path.read_text(encoding="utf-8"))

    def _encode(
        self, script: EpisodeScript, tts: TtsResult, clips: dict[int, Path], out_dir: Path, episode: int
    ) -> RenderResult:
        deps, work = self.deps, out_dir / "tmp"
        encoder: EncoderChoice = video_editor.select_encoder(deps.runner, deps.prefer_gpu, deps.fast)
        plan = self._shot_plan(script, tts, clips, work)
        clip_paths: list[Path] = []
        for shot in plan.shots:
            image = self.root / shot.image
            if shot.lip_clip is None and not image.exists():
                raise PipelineError(f"missing asset: {shot.image} (run `vcu assets generate`)")
            out = work / f"shot_{shot.index:03d}.mp4"
            deps.runner.run(video_editor.build_shot_cmd(shot, image, out, deps.fps, encoder))
            clip_paths.append(out)
        concat_list = work / "shots.txt"
        concat_list.write_text(video_editor.build_concat_list(clip_paths), encoding="utf-8")
        silent = work / "video_silent.mp4"
        deps.runner.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(silent)]
        )

        ass = work / "subtitles.ass"
        ass.write_text(
            video_editor.build_ass(tts.timeline, plan.shots[-1].start, plan.total_sec, self.cfg.channel_name),
            encoding="utf-8",
        )
        sfx_dir = self.root / "assets" / "sfx"
        if not sfx_dir.exists():
            sfx_synth.ensure_sfx_pack(sfx_dir)
        names = video_editor.ambient_for(script.location_id)
        ambient = [
            sfx_dir / f"{n}.wav" for n in names if not n.startswith("foley_") and (sfx_dir / f"{n}.wav").exists()
        ]
        foley_files = [
            sfx_dir / f"{n}.wav" for n in names if n.startswith("foley_") and (sfx_dir / f"{n}.wav").exists()
        ]
        foley = sfx_synth.detect_context_foley(script, tts.timeline, sfx_dir)
        seen_foley = {p for p, _ in foley}
        extra = [p for p in foley_files if p not in seen_foley]
        foley.extend((p, plan.total_sec * (i + 1) / (len(extra) + 1)) for i, p in enumerate(extra))
        bgm = next(iter(sorted(sfx_dir.glob("bgm.*"))), None)
        mix = work / "mix.wav"
        deps.runner.run(video_editor.build_audio_mix_cmd(tts.dialogue_wav, plan.total_sec, bgm, ambient, foley, mix))

        final = out_dir / f"ep_{episode:03d}_final.mp4"
        deps.runner.run(
            video_editor.build_final_cmd(
                silent,
                mix,
                ass,
                final,
                video_editor.grade_for_season(resolve_season(self.cfg.season, deps.month)),
                encoder,
                plan.total_sec,
                self.root / "assets" / "fonts",
            )
        )
        duration = video_editor.probe_duration(deps.runner, final)
        try:
            video_editor.enforce_gate(self.cfg.duration, duration)
        except DurationGateError:
            final.unlink(missing_ok=True)
            raise
        result = RenderResult(
            video=final,
            duration_sec=duration,
            encoder=encoder.name,
            extended_sec=plan.extended_sec,
            stages=list(deps.guard.events),
        )
        (out_dir / "render_report.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
        return result


def prepare_render(
    root: Path, runner: Runner, script_file: Path, dry_run: bool, out_dir: Path | None
) -> tuple[Pipeline, EpisodeScript, Path, int]:
    """Load + validate a script and build the pipeline for it (shared by CLI and MCP)."""
    cfg = load_config(root)
    lm = LoreManager(root, cfg.duration)
    bible, state = lm.load_bible(), lm.load_state()
    script = EpisodeScript.model_validate_json(script_file.read_text(encoding="utf-8"))
    report = validate_script(script, bible, state, cfg.duration)
    if not report.ok:
        raise PipelineError("; ".join(f"{i.code}: {i.message}" for i in report.errors))
    match = re.search(r"ep_(\d+)", out_dir.name) if out_dir else None
    episode = int(match.group(1)) if match else state.episode_count + 1
    target = out_dir or root / "output" / f"ep_{episode:03d}"
    return Pipeline(root, cfg, bible, make_deps(cfg, root, runner, dry_run)), script, target, episode
