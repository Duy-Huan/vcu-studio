"""Wiring the farm to the real pipeline: validate every episode before renting anything, then render each one."""
# ruff: noqa: F811  (pytest fixtures imported from test_cli_core are redefined as test arguments)

import json
import os
from pathlib import Path
from typing import Any

import pytest
from tests.unit.test_cli_core import inited, ready  # noqa: F401  (fixtures)

from vcu_studio.core.lore_manager import LoreManager
from vcu_studio.core.runner import SubprocessRunner
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.core.vram_guard import NullProbe, VramError
from vcu_studio.engines import farm_setup as fs
from vcu_studio.engines import render_farm as rf
from vcu_studio.engines.colab_client import ColabError, ColabVideoClient
from vcu_studio.engines.pipeline import Pipeline, PipelineError, RenderResult
from vcu_studio.engines.talk_video import ComfyVideoClient


def _write_episode(root: Path, script: dict[str, Any], number: int, board: bool = True) -> Path:
    out = root / "output" / f"ep_{number:03d}"
    (out / "storyboard").mkdir(parents=True)
    (out / "script.json").write_text(json.dumps(script), encoding="utf-8")
    if board:
        (out / "storyboard" / "storyboard.png").write_bytes(b"png")
    return out


@pytest.fixture
def two_episodes(ready: Path, sample_script: dict[str, Any]) -> list[Path]:
    first = dict(sample_script, new_setup="Chuyện mở cho tập sau")
    second = dict(sample_script, pays_off_setup_id="setup-001", new_setup="Chuyện mở tiếp")
    return [_write_episode(ready, first, 1), _write_episode(ready, second, 2)]


def test_later_episodes_validate_against_the_setups_earlier_ones_will_open(ready: Path, two_episodes) -> None:  # type: ignore[no-untyped-def]
    before = LoreManager(ready).load_state()
    planned = fs.load_episodes(ready, list(reversed(two_episodes)))
    assert [p.job.episode for p in planned] == [1, 2]
    assert LoreManager(ready).load_state() == before  # the real universe is not touched


def test_every_problem_is_reported_before_any_gpu_is_used(ready: Path, two_episodes) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(fs.FarmError, match="setup-001"):  # no folder for episode 1 next to it: its setup is missing
        fs.load_episodes(
            ready, [_write_episode(ready / "other", dict(json.loads((two_episodes[1] / "script.json").read_text())), 2)]
        )
    # episode 1 is not in this run but its folder sits beside episode 2: its setup counts as open
    assert [p.job.episode for p in fs.load_episodes(ready, two_episodes[1:])] == [2]
    (two_episodes[0] / "storyboard" / "storyboard.png").unlink()
    with pytest.raises(fs.FarmError, match="vcu storyboard"):
        fs.load_episodes(ready, two_episodes)
    assert len(fs.load_episodes(ready, two_episodes, require_storyboard=False)) == 2
    with pytest.raises(fs.FarmError, match="ep_NNN"):
        fs.load_episodes(ready, [ready / "output" / "pilot"])
    with pytest.raises(fs.FarmError, match="script.json"):
        fs.load_episodes(ready, [ready / "output" / "ep_009"])
    with pytest.raises(fs.FarmError, match="twice"):
        fs.load_episodes(ready, [two_episodes[0], two_episodes[0]], require_storyboard=False)


def test_an_episode_that_is_already_canon_can_be_rendered_again(ready: Path, two_episodes) -> None:  # type: ignore[no-untyped-def]
    lore = LoreManager(ready)
    state = lore.load_state()
    state.episode_count = 1
    lore.save_state(state)
    assert fs.load_episodes(ready, two_episodes[:1])[0].job.episode == 1


class FakePipeline:
    def __init__(self, out: Path, fail: Exception | None = None) -> None:
        self.calls: list[str] = []
        self.out, self.fail = out, fail

    def stage_tts(self, script: EpisodeScript, out: Path) -> None:
        self.calls.append("tts")
        tmp = out / "tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        (tmp / "line.wav").write_bytes(b"w")
        (tmp / "dialogue.wav").write_bytes(b"w")
        lines = [
            {"index": i, "layer": layer, "character_id": x.character_id, "text": x.text, "start": 0, "end": 1,
             "wav": str(tmp / "line.wav")}
            for i, (layer, x) in enumerate(script.ordered_lines())
        ]  # fmt: skip
        data = {"timeline": lines, "dialogue_wav": str(tmp / "dialogue.wav"), "total_sec": 70}
        (tmp / "tts.json").write_text(json.dumps(data))

    def stage_lipsync(self, script: EpisodeScript, out: Path) -> None:
        self.calls.append("video")
        if self.fail:
            raise self.fail

    def stage_edit(self, script: EpisodeScript, out: Path, episode: int) -> RenderResult:
        self.calls.append("edit")
        video = out / f"ep_{episode:03d}_final.mp4"
        video.write_bytes(b"mp4")
        result = RenderResult(video=video, duration_sec=66.0, encoder="x", extended_sec=0, stages=[])
        (out / "render_report.json").write_text(result.model_dump_json())
        return result


def _planned(ready: Path, two_episodes: list[Path]) -> fs.PlannedEpisode:
    return fs.load_episodes(ready, two_episodes[:1])[0]


def test_rendering_keeps_existing_voices_so_finished_clips_are_reused(ready: Path, two_episodes) -> None:  # type: ignore[no-untyped-def]
    planned = _planned(ready, two_episodes)
    pipe = FakePipeline(planned.job.out_dir)
    result = fs.render_episode(pipe, planned, check=lambda out: ["seg_001: hard jump"])
    assert pipe.calls == ["tts", "video", "edit"] and result.notes == ["seg_001: hard jump"]
    (planned.job.out_dir / "ep_001_final.mp4").unlink()
    again = FakePipeline(planned.job.out_dir)
    fs.render_episode(again, planned, check=lambda out: [])
    assert again.calls == ["video", "edit"]  # same lines: same audio, same clip cache keys
    changed = planned.script.model_copy(deep=True)
    changed.hook[0].text += " thêm"
    third = FakePipeline(planned.job.out_dir)
    (planned.job.out_dir / "ep_001_final.mp4").unlink()
    fs.render_episode(third, fs.PlannedEpisode(planned.job, changed), check=lambda out: [])
    assert third.calls[0] == "tts"


def test_voices_made_before_the_stamp_existed_are_matched_by_their_lines(ready: Path, two_episodes) -> None:  # type: ignore[no-untyped-def]
    planned = _planned(ready, two_episodes)
    FakePipeline(planned.job.out_dir).stage_tts(planned.script, planned.job.out_dir)
    pipe = FakePipeline(planned.job.out_dir)
    fs.render_episode(pipe, planned, check=lambda out: [])
    assert pipe.calls == ["video", "edit"]
    (planned.job.out_dir / "tmp" / "line.wav").unlink()
    (planned.job.out_dir / "ep_001_final.mp4").unlink()
    broken = FakePipeline(planned.job.out_dir)
    fs.render_episode(broken, planned, check=lambda out: [])
    assert broken.calls[0] == "tts"


def test_a_finished_episode_is_not_rendered_again_unless_forced_or_edited(ready: Path, two_episodes) -> None:  # type: ignore[no-untyped-def]
    planned = _planned(ready, two_episodes)
    fs.render_episode(FakePipeline(planned.job.out_dir), planned, check=lambda out: [])
    skip = FakePipeline(planned.job.out_dir)
    result = fs.render_episode(skip, planned, check=lambda out: [])
    assert skip.calls == [] and "already rendered" in result.notes[0]
    forced = FakePipeline(planned.job.out_dir)
    fs.render_episode(forced, planned, check=lambda out: [], force=True)
    assert "edit" in forced.calls
    later = (planned.job.out_dir / "ep_001_final.mp4").stat().st_mtime + 10
    os.utime(planned.job.out_dir / "script.json", (later, later))
    edited = FakePipeline(planned.job.out_dir)
    fs.render_episode(edited, planned, check=lambda out: [])
    assert "edit" in edited.calls


@pytest.mark.parametrize("error", [ColabError("quota"), VramError("no VRAM")])
def test_gpu_problems_retire_the_worker_other_errors_do_not(ready: Path, two_episodes, error: Exception) -> None:  # type: ignore[no-untyped-def]
    planned = _planned(ready, two_episodes)
    worker = fs.make_worker("w", {1: planned}, lambda: FakePipeline(planned.job.out_dir, error), check=lambda o: [])
    with pytest.raises(rf.WorkerLost):
        worker.render(planned.job)
    broken = fs.make_worker(
        "w", {1: planned}, lambda: FakePipeline(planned.job.out_dir, PipelineError("x")), check=lambda o: []
    )
    with pytest.raises(PipelineError):
        broken.render(planned.job)


@pytest.mark.parametrize(
    ("mode", "count", "names"),
    [
        ("gpu", 2, ["gpu"]),
        ("colab", 2, ["colab-1", "colab-2"]),
        ("parallel", 1, ["gpu", "colab-1"]),
    ],
)
def test_modes_build_the_right_workers(ready: Path, two_episodes, mode: str, count: int, names: list[str]) -> None:  # type: ignore[no-untyped-def]
    planned = fs.load_episodes(ready, two_episodes)
    workers = fs.build_workers(ready, planned, SubprocessRunner(), mode, colab_workers=count, colab_gpu="T4")
    assert [w.name for w in workers] == names
    with pytest.raises(fs.FarmError, match="at least one"):
        fs.build_workers(ready, planned, SubprocessRunner(), "colab", colab_workers=0)


def test_colab_pipelines_never_touch_the_local_card(ready: Path) -> None:
    local = fs.local_pipeline(ready, SubprocessRunner())
    remote_client = ColabVideoClient(SubprocessRunner(), session="s")
    remote = fs.colab_pipeline(ready, SubprocessRunner(), remote_client)
    assert isinstance(local, Pipeline) and isinstance(local.deps.video.client, ComfyVideoClient)  # type: ignore[union-attr]
    assert remote.deps.video.client is remote_client  # type: ignore[union-attr]
    assert isinstance(remote.deps.guard.probe, NullProbe) and remote.deps.prefer_gpu is False
    assert remote.deps.aligner.device == "cpu" and local.deps.aligner.device == "cuda"  # type: ignore[attr-defined]
    remote.deps.guard.release()  # must not empty the local card's cache while it is rendering


def test_built_workers_render_with_their_own_gpu_and_report_qc(ready: Path, two_episodes, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    planned = fs.load_episodes(ready, two_episodes[:1])
    used: list[str] = []

    def fake(kind: str):  # type: ignore[no-untyped-def]
        def make(*_args: Any) -> FakePipeline:
            used.append(kind)
            return FakePipeline(planned[0].job.out_dir)

        return make

    monkeypatch.setattr(fs, "local_pipeline", fake("local"))
    monkeypatch.setattr(fs, "colab_pipeline", fake("colab"))
    flagged = type("Report", (), {"flagged": lambda self: ["seg_000: frozen"]})()
    monkeypatch.setattr(fs.clip_qc, "check_episode", lambda out, runner: flagged)
    workers = fs.build_workers(ready, planned, SubprocessRunner(), "parallel", force=True)
    assert [w.render(planned[0].job).notes for w in workers] == [["seg_000: frozen"]] * 2
    assert used == ["local", "colab"]
    for w in workers:
        w.close()
