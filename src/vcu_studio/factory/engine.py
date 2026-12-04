"""The factory floor: two lanes (local GPU, one long-lived Colab GPU) that draw storyboards and render episodes, and a
finisher that checks quality, delivers and commits the episodes in story order. Everything external goes through a
Launcher (background jobs) or a Runner (short commands), so it is tested without a GPU."""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.core.duration_policy import DurationPolicy
from vcu_studio.core.runner import CommandError, Runner
from vcu_studio.factory import quality
from vcu_studio.factory.config import FactoryConfig
from vcu_studio.factory.episodes import (
    EpisodeStatus,
    committed_count,
    episode_dir,
    final_video,
    finished_video,
    read_hold,
    scan,
    season_of,
)
from vcu_studio.factory.scheduler import Device, Task, pick

STATE_FILE = "factory_state.json"
PAUSE_FILE = "factory.pause"


class Handle(Protocol):
    def poll(self) -> int | None: ...


class Launcher(Protocol):
    def start(self, cmd: list[str], env: dict[str, str], log: Path) -> Handle: ...


class PopenLauncher:
    def start(self, cmd: list[str], env: dict[str, str], log: Path) -> Handle:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("ab") as out:
            return subprocess.Popen(
                cmd, stdout=out, stderr=subprocess.STDOUT, env={**os.environ, **env}, start_new_session=True
            )


@dataclass
class Job:
    task: Task
    device: Device
    handle: Handle
    log: Path
    started: float


@dataclass
class Factory:
    root: Path
    cfg: FactoryConfig
    launcher: Launcher
    runner: Runner
    policy: DurationPolicy
    prepare: Callable[[int], bool]  # builds output/ep_NNN/script.json from the story; False if it cannot
    now: Callable[[], float] = time.time
    jobs: dict[str, Job | None] = field(default_factory=lambda: {"gpu": None, "colab": None})
    tries: dict[str, int] = field(default_factory=dict)
    retry_at: dict[int, float] = field(default_factory=dict)
    events: deque[str] = field(default_factory=lambda: deque(maxlen=300))
    colab_up: bool | None = None
    colab_units: dict[str, float] = field(default_factory=dict)
    last_keepalive: float = 0.0

    # ------------------------------------------------------------------ helpers
    def say(self, text: str) -> None:
        line = f"{time.strftime('%m-%d %H:%M', time.localtime(self.now()))} {text}"
        self.events.append(line)
        print(line, flush=True)

    def paused(self) -> bool:
        return (self.root / "data" / PAUSE_FILE).exists()

    def devices(self) -> list[Device]:
        return [d for d, on in (("gpu", self.cfg.local), ("colab", self.cfg.colab)) if on]  # type: ignore[misc]

    def statuses(self) -> list[EpisodeStatus]:
        committed = committed_count(self.root)
        return [
            scan(self.root, n, committed, self.cfg.settle_sec, self.now)
            for n in range(committed + 1, self.cfg.last_episode + 1)
        ]

    def claim(self, task: Task, on: bool) -> None:
        file = episode_dir(self.root, task.episode) / f".{task.kind}.claim"
        if on:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(str(self.now()), encoding="utf-8")
        else:
            file.unlink(missing_ok=True)

    def hold(self, episode: int, reasons: list[str]) -> None:
        folder = episode_dir(self.root, episode)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ".hold").write_text(json.dumps(reasons, ensure_ascii=False), encoding="utf-8")
        self.say(f"HOLD ep{episode}: {'; '.join(reasons)}")

    # ------------------------------------------------------------------ jobs
    def command(self, task: Task, device: Device) -> tuple[list[str], dict[str, str]]:
        script = f"output/ep_{task.episode:03d}/script.json"
        out = f"output/ep_{task.episode:03d}"
        env = {"VCU_COLAB_KEEP": self.cfg.colab_session} if device == "colab" else {}
        if task.kind == "board":
            cmd = ["vcu", "storyboard", "--script", script, "--out-dir", out]
            return (cmd + ["--colab-gpu", self.cfg.colab_gpu], env) if device == "colab" else (cmd, env)
        if device == "colab":
            return [
                "vcu",
                "farm",
                out,
                "--mode",
                "colab",
                "--colab-workers",
                "1",
                "--colab-gpu",
                self.cfg.colab_gpu,
            ], env
        return ["vcu", "farm", out, "--mode", "gpu"], env

    def start(self, device: Device, task: Task) -> None:
        if task.kind == "board" and not (episode_dir(self.root, task.episode) / "script.json").exists():
            if not self.prepare(task.episode):
                self.fail(task, "the script could not be built from the story")
                return
        self.claim(task, True)
        cmd, env = self.command(task, device)
        log = self.root / "output" / "factory_logs" / f"{task.kind}_{task.episode:03d}_{device}.log"
        self.jobs[device] = Job(task, device, self.launcher.start(cmd, env, log), log, self.now())
        self.say(f"[{device}] {task.kind} ep{task.episode} started")

    def fail(self, task: Task, why: str) -> None:
        key = f"{task.kind}:{task.episode}"
        self.tries[key] = self.tries.get(key, 0) + 1
        self.say(f"{task.kind} ep{task.episode} failed ({self.tries[key]}/{self.cfg.max_tries}): {why}")
        if self.tries[key] >= self.cfg.max_tries:
            self.hold(task.episode, [f"{task.kind} failed {self.tries[key]} times: {why}"])
        else:
            self.retry_at[task.episode] = self.now() + self.cfg.retry_sec

    def tail(self, log: Path) -> str:
        lines = (
            [x for x in log.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
            if log.exists()
            else []
        )
        return lines[-1][:200] if lines else "no output"

    def reap(self) -> None:
        for device, job in self.jobs.items():
            code = job.handle.poll() if job else None
            if job is None or code is None:
                continue
            self.jobs[device] = None
            task = job.task
            done = (
                (episode_dir(self.root, task.episode) / "storyboard" / "storyboard.png").exists()
                if task.kind == "board"
                else final_video(self.root, task.episode).exists()
            )
            if task.kind == "board":
                self.claim(task, False)
            if done:
                self.say(f"[{device}] {task.kind} ep{task.episode} finished")
            else:
                self.claim(task, False)
                self.fail(task, self.tail(job.log))

    # ------------------------------------------------------------------ finishing
    def duration(self, video: Path) -> float | None:
        try:
            out = self.runner.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)]
            )
            return float(out.strip())
        except (CommandError, ValueError):
            return None

    def deliver(self, episode: int) -> bool:
        folder = f"output/ep_{episode:03d}"
        video = final_video(self.root, episode)
        try:
            self.runner.run(["vcu", "qc", "--out-dir", folder])
        except CommandError as exc:
            self.say(f"qc ep{episode} could not run: {exc}")
        reasons = quality.judge(
            episode_dir(self.root, episode) / "qc" / "qc_report.json", self.duration(video), self.policy, self.cfg
        )
        if reasons:
            self.hold(episode, reasons)
            return False
        if self.cfg.drive_dir:
            target = Path(self.cfg.drive_dir) / f"season_{season_of(episode):02d}" / f"episode_{episode:03d}.mp4"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(video.read_bytes())
        try:
            self.runner.run(["vcu", "lore", "commit", "--script", f"{folder}/script.json", "--video", str(video)])
        except CommandError as exc:
            self.say(f"lore commit ep{episode} failed: {exc}")
            return False
        self.say(f"ep{episode} delivered and committed")
        return committed_count(self.root) >= episode

    def finish(self) -> None:
        """Deliver the next episode in story order while it is finished and not held."""
        while True:
            n = committed_count(self.root) + 1
            if (
                n > self.cfg.last_episode
                or read_hold(self.root, n)
                or not finished_video(self.root, n, self.cfg.settle_sec, self.now)
            ):
                return
            if not self.deliver(n):
                return

    # ------------------------------------------------------------------ colab session
    def keepalive(self) -> None:
        if not self.cfg.colab or self.now() - self.last_keepalive < self.cfg.keepalive_sec:
            return
        self.last_keepalive = self.now()
        try:
            up = f"[{self.cfg.colab_session}]" in self.runner.run(["vcu-colab", "sessions"])
        except CommandError:
            return
        if up:
            ping = self.root / "data" / "colab_ping.py"
            ping.write_text('print("ping")\n', encoding="utf-8")
            try:
                self.runner.run(["vcu-colab", "exec", "-s", self.cfg.colab_session, "-f", str(ping)])
            except CommandError:
                pass
        self.read_units()
        if up != self.colab_up:
            self.say(
                f"colab session {self.cfg.colab_session} is {'up' if up else 'not running (the next render rents it again)'}"
            )
            self.colab_up = up

    def read_units(self) -> None:
        try:
            text = self.runner.run(["vcu-colab", "usage"])
        except CommandError:
            return
        for key, pattern in (("balance", r"balance:\s*([\d.]+)"), ("rate", r"rate:\s*([\d.]+)")):
            match = re.search(pattern, text)
            if match:
                self.colab_units[key] = float(match.group(1))

    def forgive(self) -> None:
        """A person released a held episode (removed `.hold`): its failed attempts no longer count."""
        for key in [k for k, n in self.tries.items() if n >= self.cfg.max_tries]:
            if not read_hold(self.root, int(key.split(":")[1])):
                del self.tries[key]

    # ------------------------------------------------------------------ main loop
    def tick(self) -> None:
        self.forgive()
        self.reap()
        self.finish()
        self.keepalive()
        if not self.paused():
            episodes = self.statuses()
            blocked = {n for n, t in self.retry_at.items() if t > self.now()}
            for device in self.devices():
                if self.jobs[device] is None:
                    task = pick(device, episodes, self.cfg, blocked)
                    if task:
                        self.start(device, task)
                        episodes = self.statuses()
        self.save()

    def save(self) -> None:
        state = {
            "updated": self.now(),
            "paused": self.paused(),
            "committed": committed_count(self.root),
            "last_episode": self.cfg.last_episode,
            "colab_up": self.colab_up,
            "colab_units": self.colab_units,
            "lanes": {
                d: ({"kind": j.task.kind, "episode": j.task.episode, "since": j.started} if j else None)
                for d, j in self.jobs.items()
            },
            "events": list(self.events)[-80:],
        }
        atomic_write_text(self.root / "data" / STATE_FILE, json.dumps(state, ensure_ascii=False, indent=1))

    def run(self, rounds: int | None = None, sleep: Callable[[float], None] = time.sleep) -> None:
        """Tick for ever (or `rounds` times, for tests)."""
        done = 0
        while rounds is None or done < rounds:
            self.tick()
            done += 1
            sleep(self.cfg.tick_sec)
