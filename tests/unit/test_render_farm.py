"""Several episodes, several GPUs: whoever is free takes the next episode; everything lands in local folders."""

import json
import threading
from pathlib import Path
from typing import Any

import pytest

from vcu_studio.engines import render_farm as rf


def _jobs(tmp_path: Path, n: int) -> list[rf.EpisodeJob]:
    return [rf.EpisodeJob(episode=i, out_dir=tmp_path / f"ep_{i:03d}") for i in range(1, n + 1)]


def _ok(job: rf.EpisodeJob) -> rf.EpisodeResult:
    return rf.EpisodeResult(video=job.out_dir / "v.mp4", duration_sec=65.0)


def test_episodes_alternate_between_workers_then_go_to_whoever_is_free(tmp_path: Path) -> None:
    gate = threading.Event()
    done: list[tuple[str, int]] = []

    def slow(job: rf.EpisodeJob) -> rf.EpisodeResult:
        assert gate.wait(5)
        done.append(("gpu", job.episode))
        return _ok(job)

    def fast(job: rf.EpisodeJob) -> rf.EpisodeResult:
        done.append(("colab", job.episode))
        if job.episode == 4:
            gate.set()
        return _ok(job)

    workers = [rf.Worker("gpu", slow), rf.Worker("colab-1", fast)]
    report = rf.run_farm(_jobs(tmp_path, 4), workers, tmp_path / "farm.json")
    assert [(e.episode, e.worker) for e in report.episodes] == [
        (1, "gpu"), (2, "colab-1"), (3, "colab-1"), (4, "colab-1")
    ]  # fmt: skip
    assert report.ok and json.loads((tmp_path / "farm.json").read_text())["episodes"][0]["status"] == "done"


def test_both_workers_really_run_at_the_same_time(tmp_path: Path) -> None:
    together = threading.Barrier(2, timeout=5)

    def work(job: rf.EpisodeJob) -> rf.EpisodeResult:
        together.wait()
        return _ok(job)

    assert rf.run_farm(_jobs(tmp_path, 2), [rf.Worker("a", work), rf.Worker("b", work)], tmp_path / "f.json").ok


def test_a_lost_colab_session_hands_its_episode_to_another_worker(tmp_path: Path) -> None:
    closed: list[str] = []
    taken = threading.Event()

    def dies(job: rf.EpisodeJob) -> rf.EpisodeResult:
        taken.set()
        raise rf.WorkerLost("quota exhausted")

    def steady(job: rf.EpisodeJob) -> rf.EpisodeResult:
        assert taken.wait(5)
        return _ok(job)

    workers = [
        rf.Worker("gpu", steady, close=lambda: closed.append("gpu")),
        rf.Worker("colab-1", dies, close=lambda: closed.append("colab-1")),
    ]
    report = rf.run_farm(_jobs(tmp_path, 3), workers, tmp_path / "f.json")
    assert report.ok and {e.worker for e in report.episodes} == {"gpu"}
    assert sorted(closed) == ["colab-1", "gpu"] and report.retired == {"colab-1": "quota exhausted"}


def test_when_every_worker_is_lost_the_rest_is_reported_not_silently_dropped(tmp_path: Path) -> None:
    def dies(job: rf.EpisodeJob) -> rf.EpisodeResult:
        raise rf.WorkerLost("gone")

    report = rf.run_farm(_jobs(tmp_path, 3), [rf.Worker("colab-1", dies)], tmp_path / "f.json")
    assert not report.ok and [e.status for e in report.episodes] == ["not_rendered"] * 3


def test_a_broken_episode_is_retried_once_then_failed_and_others_continue(tmp_path: Path) -> None:
    tries: list[int] = []

    def work(job: rf.EpisodeJob) -> rf.EpisodeResult:
        tries.append(job.episode)
        if job.episode == 1:
            raise ValueError("bad shot")
        return _ok(job)

    report = rf.run_farm(_jobs(tmp_path, 2), [rf.Worker("gpu", work)], tmp_path / "f.json")
    assert tries.count(1) == 2 and [e.status for e in report.episodes] == ["failed", "done"]
    assert "bad shot" in (report.episodes[0].error or "")


def test_closing_errors_do_not_hide_results(tmp_path: Path) -> None:
    def boom() -> None:
        raise OSError("close failed")

    report = rf.run_farm(_jobs(tmp_path, 1), [rf.Worker("gpu", _ok, close=boom)], tmp_path / "f.json")
    assert report.ok


def test_interrupting_still_releases_the_workers(tmp_path: Path) -> None:
    closed: list[bool] = []

    def interrupted(*_: Any) -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        rf.run_farm(
            _jobs(tmp_path, 1), [rf.Worker("c", _ok, close=lambda: closed.append(True))], tmp_path / "f.json",
            wait=interrupted,
        )  # fmt: skip
    assert closed == [True]


def test_an_idle_worker_waits_because_an_episode_may_come_back(tmp_path: Path) -> None:
    def dies_late(job: rf.EpisodeJob) -> rf.EpisodeResult:
        threading.Event().wait(1.2)  # the other worker has run out of queue by now
        raise rf.WorkerLost("disconnected late")

    report = rf.run_farm(_jobs(tmp_path, 2), [rf.Worker("colab-1", dies_late), rf.Worker("gpu", _ok)], tmp_path / "f")
    assert report.ok and [e.worker for e in report.episodes] == ["gpu", "gpu"]
