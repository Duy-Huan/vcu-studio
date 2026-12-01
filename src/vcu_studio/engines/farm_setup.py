"""Connect the render farm to the real pipeline: check every episode up front, then render each on a local or Colab GPU.

Outputs, voices, clip cache and the final video always stay in the episode's local folder, whichever GPU draws the
frames, so an episode that moves from a lost Colab session to the local card resumes where it stopped.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import re
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Literal, NamedTuple

from vcu_studio.config import load_config
from vcu_studio.core.lore_manager import LoreManager
from vcu_studio.core.models import Setup, UniverseState
from vcu_studio.core.runner import Runner
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.core.vram_guard import NullProbe, VramError, VramGuard
from vcu_studio.engines import clip_qc, video_editor
from vcu_studio.engines.colab_client import ColabError, ColabVideoClient
from vcu_studio.engines.pipeline import Pipeline, RenderResult, make_deps
from vcu_studio.engines.render_farm import EpisodeJob, EpisodeResult, Worker, WorkerLost
from vcu_studio.engines.script_builder import validate_script
from vcu_studio.engines.talk_video import TalkVideoEngine
from vcu_studio.engines.tts_engine import TtsResult

Mode = Literal["gpu", "colab", "parallel"]
# Lore rules that only apply when an episode first becomes canon, not when a canon episode is rendered again.
_CANON_ONLY = ("BAD_SETUP", "MUST_PAY_OFF_SETUP")


class FarmError(Exception):
    code = "FARM_INVALID"


class PlannedEpisode(NamedTuple):
    job: EpisodeJob
    script: EpisodeScript


def _pretend_canon(state: UniverseState, episode: int, script: EpisodeScript) -> None:
    """Apply the setups of an episode in memory, so the next one validates as it will after the real lore commit."""
    for setup in state.open_setups:
        if setup.id == script.pays_off_setup_id:
            setup.resolved_ep = episode
    state.open_setups.append(Setup(id=f"setup-{episode:03d}", created_ep=episode, text=script.new_setup, characters=[]))


def load_episodes(root: Path, out_dirs: list[Path], require_storyboard: bool = True) -> list[PlannedEpisode]:
    """Read and validate all episodes in story order; report every problem before any GPU is rented."""
    cfg = load_config(root)
    lore = LoreManager(root, cfg.duration)
    bible, state = lore.load_bible(), lore.load_state()
    committed = state.episode_count
    numbered: list[tuple[int, Path]] = []
    problems: list[str] = []
    for folder in out_dirs:
        match = re.fullmatch(r"ep_(\d+)", folder.name)
        if not match:
            problems.append(f"{folder}: the folder must be named ep_NNN")
        else:
            numbered.append((int(match.group(1)), folder))
    if len({n for n, _ in numbered}) != len(numbered):
        problems.append("the same episode number is listed twice")
    planned: list[PlannedEpisode] = []
    for number, folder in sorted(numbered):
        file = folder / "script.json"
        if not file.exists():
            problems.append(f"{folder}: missing script.json")
            continue
        script = EpisodeScript.model_validate_json(file.read_text(encoding="utf-8"))
        errors = validate_script(script, bible, state, cfg.duration).errors
        if number <= committed:
            errors = [e for e in errors if e.code not in _CANON_ONLY]
        else:
            _pretend_canon(state, number, script)
        problems += [f"ep {number:03d} {e.code}: {e.message}" for e in errors]
        if require_storyboard and not (folder / "storyboard" / "storyboard.png").exists():
            problems.append(f"ep {number:03d}: no storyboard yet (run `vcu storyboard` and review the sheet first)")
        planned.append(PlannedEpisode(EpisodeJob(episode=number, out_dir=folder), script))
    if problems:
        raise FarmError("; ".join(problems))
    return planned


def local_pipeline(root: Path, runner: Runner) -> Pipeline:
    cfg = load_config(root)
    bible = LoreManager(root, cfg.duration).load_bible()
    return Pipeline(root, cfg, bible, make_deps(cfg, root, runner, dry_run=False))


def colab_pipeline(root: Path, runner: Runner, client: ColabVideoClient) -> Pipeline:
    """Same pipeline, but GPU graphs go to Colab and everything else stays off the local card."""
    pipeline = local_pipeline(root, runner)
    pipeline.deps = dataclasses.replace(
        pipeline.deps,
        video=TalkVideoEngine(root, client, runner),
        guard=VramGuard(NullProbe(), lambda: None),
        prefer_gpu=False,
        aligner=video_editor.WhisperAligner(device="cpu"),
    )
    return pipeline


def _voice_stamp(script: EpisodeScript) -> str:
    spoken = [
        line.model_dump(mode="json", exclude={"shot", "angle", "reactions", "action"})
        for _, line in script.ordered_lines()
    ]
    return hashlib.sha256(json.dumps(spoken, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _voices_match(script: EpisodeScript, out_dir: Path) -> bool:
    saved = out_dir / "tmp" / "tts.json"
    if not saved.exists():
        return False
    tts = TtsResult.model_validate_json(saved.read_text(encoding="utf-8"))
    if not all(Path(e.wav).exists() for e in tts.timeline) or not tts.dialogue_wav.exists():
        return False
    stamp = out_dir / "tmp" / "tts.stamp"
    if stamp.exists():
        return stamp.read_text() == _voice_stamp(script)
    made = [(e.layer, e.character_id, e.text) for e in tts.timeline]
    return made == [(layer, line.character_id, line.text) for layer, line in script.ordered_lines()]


def _finished(out_dir: Path) -> RenderResult | None:
    report = out_dir / "render_report.json"
    if not report.exists():
        return None
    result = RenderResult.model_validate_json(report.read_text(encoding="utf-8"))
    video = Path(result.video)
    if not video.exists() or (out_dir / "script.json").stat().st_mtime > video.stat().st_mtime:
        return None
    return result


def render_episode(
    pipeline: Pipeline, planned: PlannedEpisode, check: Callable[[Path], list[str]], force: bool = False
) -> EpisodeResult:
    job, script = planned
    done = None if force else _finished(job.out_dir)
    if done:
        return EpisodeResult(video=done.video, duration_sec=done.duration_sec, notes=["already rendered, skipped"])
    # New audio changes every clip cache key, so voices are only synthesised again when the spoken lines changed.
    if not _voices_match(script, job.out_dir):
        pipeline.stage_tts(script, job.out_dir)
    (job.out_dir / "tmp" / "tts.stamp").write_text(_voice_stamp(script))
    pipeline.stage_lipsync(script, job.out_dir)
    result = pipeline.stage_edit(script, job.out_dir, job.episode)
    return EpisodeResult(video=result.video, duration_sec=result.duration_sec, notes=check(job.out_dir))


def make_worker(
    name: str,
    planned: dict[int, PlannedEpisode],
    pipeline: Callable[[], Pipeline],
    check: Callable[[Path], list[str]],
    force: bool = False,
    close: Callable[[], None] | None = None,
) -> Worker:
    def render(job: EpisodeJob) -> EpisodeResult:
        try:
            return render_episode(pipeline(), planned[job.episode], check, force)
        except (ColabError, VramError) as exc:
            raise WorkerLost(str(exc)) from exc

    return Worker(name, render, close)


def build_workers(
    root: Path,
    planned: list[PlannedEpisode],
    runner: Runner,
    mode: Mode,
    colab_workers: int = 1,
    colab_gpu: str = "T4",
    force: bool = False,
) -> list[Worker]:
    if mode != "gpu" and colab_workers < 1:
        raise FarmError("colab modes need at least one colab worker")
    episodes = {p.job.episode: p for p in planned}

    def check(out_dir: Path) -> list[str]:
        return clip_qc.check_episode(out_dir, runner).flagged()

    workers: list[Worker] = []
    if mode != "colab":
        workers.append(make_worker("gpu", episodes, lambda: local_pipeline(root, runner), check, force))
    if mode != "gpu":
        run_id = uuid.uuid4().hex[:6]  # sessions of two farm runs must never collide
        for number in range(1, colab_workers + 1):
            client = ColabVideoClient(runner, session=f"vcu-{run_id}-{number}", gpu=colab_gpu)
            workers.append(
                make_worker(
                    f"colab-{number}",
                    episodes,
                    lambda c=client: colab_pipeline(root, runner, c),  # type: ignore[misc]
                    check,
                    force,
                    client.close,
                )
            )
    return workers
