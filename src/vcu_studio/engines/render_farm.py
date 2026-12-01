"""Render several episodes on several GPUs at once.

One shared queue: the first round hands episode N to worker 1, N+1 to worker 2, ... and after that whoever is free
takes the next one, so a fast card never waits for a slow one. A worker that loses its GPU is retired and its episode
goes back to the front of the queue (finished clips are cached locally, so the next worker resumes). A failing episode
is retried once. Progress is written to a JSON report after every change.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from vcu_studio.core.atomic import atomic_write_text

MAX_ATTEMPTS = 2
Status = Literal["queued", "rendering", "done", "failed", "not_rendered"]


class WorkerLost(Exception):
    """This worker's GPU is gone (Colab quota or disconnect, no free VRAM): not the episode's fault."""


class EpisodeJob(BaseModel):
    episode: int
    out_dir: Path


class EpisodeResult(BaseModel):
    video: Path
    duration_sec: float
    notes: list[str] = []


class EpisodeState(BaseModel):
    episode: int
    status: Status = "queued"
    worker: str | None = None
    attempts: int = 0
    minutes: float | None = None
    result: EpisodeResult | None = None
    error: str | None = None


class FarmReport(BaseModel):
    episodes: list[EpisodeState]
    retired: dict[str, str] = {}

    @property
    def ok(self) -> bool:
        return all(e.status == "done" for e in self.episodes)


class Worker:
    def __init__(
        self, name: str, render: Callable[[EpisodeJob], EpisodeResult], close: Callable[[], None] | None = None
    ) -> None:
        self.name, self.render, self.close = name, render, close or (lambda: None)


def _join(threads: list[threading.Thread]) -> None:
    for thread in threads:
        while thread.is_alive():
            thread.join(0.5)  # short waits keep Ctrl-C responsive


class _Farm:
    def __init__(self, jobs: list[EpisodeJob], report_path: Path, say: Callable[[str], None]) -> None:
        self.queue: deque[EpisodeJob] = deque(jobs)
        self.states = {j.episode: EpisodeState(episode=j.episode) for j in jobs}
        self.report = FarmReport(episodes=list(self.states.values()))
        self.path, self.say = report_path, say
        self.lock = threading.Condition()
        self.running = 0
        self.stopping = False

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.path, self.report.model_dump_json(indent=2))

    def take(self, worker: Worker) -> EpisodeJob | None:
        """The next episode, waiting while another worker might still hand one back."""
        with self.lock:
            while not self.queue and self.running and not self.stopping:
                self.lock.wait(0.5)
            if self.stopping or not self.queue:
                return None
            job = self.queue.popleft()
            self.running += 1
            state = self.states[job.episode]
            state.status, state.worker, state.error = "rendering", worker.name, None
            self.save()
        self.say(f"ep {job.episode:03d} -> {worker.name}")
        return job

    def finish(self, job: EpisodeJob, started: float, result: EpisodeResult) -> None:
        with self.lock:
            state = self.states[job.episode]
            state.status, state.result = "done", result
            state.minutes = round((time.monotonic() - started) / 60, 1)
            self.running -= 1
            self.save()
            self.lock.notify_all()
        self.say(f"ep {job.episode:03d} done on {state.worker}: {result.video} ({result.duration_sec:.1f}s)")

    def fail(self, job: EpisodeJob, error: Exception, worker: Worker) -> bool:
        """Returns False when the worker must stop taking work."""
        lost = isinstance(error, WorkerLost)
        with self.lock:
            state = self.states[job.episode]
            state.error = f"{type(error).__name__}: {error}"
            if lost:
                self.report.retired[worker.name] = str(error)
            else:
                state.attempts += 1
            if lost or state.attempts < MAX_ATTEMPTS:
                state.status = "queued"
                self.queue.appendleft(job)
            else:
                state.status = "failed"
            self.running -= 1
            self.save()
            self.lock.notify_all()
        self.say(f"ep {job.episode:03d} on {worker.name}: {state.error}" + (" -> worker retired" if lost else ""))
        return not lost

    def work(self, worker: Worker, job: EpisodeJob | None) -> None:
        while job is not None:
            started = time.monotonic()
            try:
                result = worker.render(job)
            except Exception as exc:  # one broken episode or GPU must not take the farm down
                if not self.fail(job, exc, worker):
                    return
            else:
                self.finish(job, started, result)
            job = self.take(worker)


def run_farm(
    jobs: list[EpisodeJob],
    workers: list[Worker],
    report_path: Path,
    say: Callable[[str], None] = lambda _line: None,
    wait: Callable[[list[threading.Thread]], None] = _join,
) -> FarmReport:
    farm = _Farm(jobs, report_path, say)
    try:
        first = [(w, farm.take(w) if farm.queue else None) for w in workers]  # fixed order: episodes alternate
        threads = [threading.Thread(target=farm.work, args=(w, job), daemon=True) for w, job in first]
        for thread in threads:
            thread.start()
        wait(threads)
        for state in farm.states.values():
            if state.status == "queued":
                state.status = "not_rendered"
        farm.save()
    finally:
        with farm.lock:
            farm.stopping = True
            farm.lock.notify_all()
        for worker in workers:
            try:
                worker.close()
            except Exception as exc:  # releasing one GPU must not stop the others from being released
                say(f"closing {worker.name} failed: {exc}")
    return farm.report
