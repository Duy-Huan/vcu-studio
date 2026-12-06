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
from typing import Any, Protocol

from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.core.duration_policy import DurationPolicy
from vcu_studio.core.runner import CommandError, Runner
from vcu_studio.engines import comfy_memory
from vcu_studio.factory import colab, orders, preflight, publish, quality, settings
from vcu_studio.factory.alerts import Alerts
from vcu_studio.factory.config import FactoryConfig
from vcu_studio.factory.drive import drive_status
from vcu_studio.factory.episodes import (
    EpisodeStatus,
    committed_count,
    episode_dir,
    final_video,
    finished_video,
    has_shots,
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


class WatchHandle:
    """Follows a job somebody else started (an older script, a previous factory run) by looking for its process."""

    def __init__(self, alive: Callable[[], bool]) -> None:
        self.alive = alive

    def poll(self) -> int | None:
        return None if self.alive() else 0


LIVE_JOB = re.compile(r"vcu (farm|storyboard) .*?output/ep_(\d{3})")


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
    base: FactoryConfig | None = None
    comfy_alive: Callable[[str], bool] = comfy_memory._alive
    comfy_spawn: Callable[[list[str], Path], None] = comfy_memory._spawn
    comfy_started: float = -1e9
    comfy_misses: int = 0
    last_fetch: float = -1e9
    check: Callable[[int, int], dict[str, Any]] | None = None  # preflight over (first episode, how many)
    last_check: float = -1e9
    check_due: bool = True
    alerts: Alerts | None = None
    colab_idle_since: float | None = None
    colab_opened: float | None = None
    colab_level: int = 0
    colab_level_since: float = 0.0
    over_budget: bool = False
    stories_head: str | None = None
    colab_paused: bool = False
    last_keepalive: float = 0.0
    post_retry_at: float = 0.0

    # ------------------------------------------------------------------ helpers
    def say(self, text: str) -> None:
        line = f"{time.strftime('%m-%d %H:%M', time.localtime(self.now()))} {text}"
        self.events.append(line)
        print(line, flush=True)

    def alert(self, kind: str, text: str, key: str = "") -> None:
        if self.alerts is not None:
            self.alerts.send(kind, text, key)

    def paused(self) -> bool:
        return (self.root / "data" / PAUSE_FILE).exists()

    def devices(self) -> list[Device]:
        colab = self.cfg.colab and not self.colab_paused
        return [d for d, on in (("gpu", self.cfg.local), ("colab", colab)) if on]  # type: ignore[misc]

    def statuses(self) -> list[EpisodeStatus]:
        committed = committed_count(self.root)
        ordered, _ = orders.priority(self.root)
        last = max([self.cfg.last_episode, *ordered])
        return [scan(self.root, n, committed, self.cfg.settle_sec, self.now) for n in range(committed + 1, last + 1)]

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
        self.alert("hold", f"episode {episode} is held: {'; '.join(reasons)[:200]}", str(episode))

    # ------------------------------------------------------------------ jobs
    def colab_gpu_now(self) -> str:
        """The GPU to ask Colab for: colab_gpu, or the next of colab_fallback after 503s (the first is tried again after 30 minutes)."""
        if self.colab_level and self.now() - self.colab_level_since > 1800:
            self.colab_level = 0
        chain = [self.cfg.colab_gpu, *self.cfg.colab_fallback]
        return chain[min(self.colab_level, len(chain) - 1)]

    def command(self, task: Task, device: Device) -> tuple[list[str], dict[str, str]]:
        script = f"output/ep_{task.episode:03d}/script.json"
        out = f"output/ep_{task.episode:03d}"
        env = {"VCU_COLAB_KEEP": self.cfg.colab_session} if device == "colab" else {}
        if task.kind == "board":
            cmd = ["vcu", "storyboard", "--script", script, "--out-dir", out]
            return (cmd + ["--colab-gpu", self.colab_gpu_now()], env) if device == "colab" else (cmd, env)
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
                self.colab_gpu_now(),
            ], env
        return ["vcu", "farm", out, "--mode", "gpu"], env

    def start(self, device: Device, task: Task) -> None:
        if not has_shots(self.root, task.episode):  # also a render: the script of a drawn board may have been dropped
            try:
                built = self.prepare(task.episode)
            except Exception as exc:  # noqa: BLE001 - one bad story must never stop the factory
                self.fail(task, f"building the script crashed: {type(exc).__name__}: {exc}")
                return
            if not built:
                self.fail(task, "the script could not be built from the story")
                return
        self.claim(task, True)
        cmd, env = self.command(task, device)
        log = self.root / "output" / "factory_logs" / f"{task.kind}_{task.episode:03d}_{device}.log"
        self.jobs[device] = Job(task, device, self.launcher.start(cmd, env, log), log, self.now())
        self.say(f"[{device}] {task.kind} ep{task.episode} started")

    def fail(self, task: Task, why: str, device: Device | None = None) -> None:
        key = f"{task.kind}:{task.episode}"
        self.tries[key] = self.tries.get(key, 0) + 1
        self.say(f"{task.kind} ep{task.episode} failed ({self.tries[key]}/{self.cfg.max_tries}): {why}")
        if (
            device == "colab"
            and self.cfg.colab_fallback
            and any(word in why for word in ("503", "Unavailable", "Allocation"))
        ):
            self.colab_level, self.colab_level_since = self.colab_level + 1, self.now()
            self.say(f"Google has no {self.colab_gpu_now()} now: the next Colab try asks for another GPU")
            self.alert("colab", f"No free GPU of the preferred kind: asking for {self.colab_gpu_now()}", "fallback")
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
                self.fail(task, self.tail(job.log), job.device)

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
            episode_dir(self.root, episode) / "qc" / "qc_report.json",
            self.duration(video),
            self.policy,
            self.cfg,
            reviewed=(episode_dir(self.root, episode) / ".reviewed").exists(),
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
        self.colab_opened = (self.colab_opened if self.colab_opened is not None else self.now()) if up else None

    def read_units(self) -> None:
        try:
            text = self.runner.run(["vcu-colab", "usage"])
        except CommandError:
            return
        for key, pattern in (("balance", r"balance:\s*([\d.]+)"), ("rate", r"rate:\s*([\d.]+)")):
            match = re.search(pattern, text)
            if match:
                self.colab_units[key] = float(match.group(1))
        if "balance" in self.colab_units:
            colab.record(
                self.root,
                self.colab_units["balance"],
                self.colab_units.get("rate", 0.0),
                committed_count(self.root),
                self.now(),
            )

    def forgive(self) -> None:
        """A person released a held episode (removed `.hold`): its failed attempts no longer count."""
        for key in [k for k, n in self.tries.items() if n >= self.cfg.max_tries]:
            if not read_hold(self.root, int(key.split(":")[1])):
                del self.tries[key]

    # ------------------------------------------------------------------ the local ComfyUI
    def comfy_ready(self) -> bool:
        """Is the local ComfyUI answering? If it died (it did, mid-episode), start it again (at most every 5 minutes) and
        hold the GPU lane's next job until it answers."""
        url = self.cfg.comfyui_url
        if self.comfy_alive(url):
            self.comfy_misses = 0
            return True
        self.comfy_misses += 1  # a busy server can miss one answer: restart only after three in a row
        host, _, port = url.split("://", 1)[-1].partition(":")
        if self.comfy_misses >= 3 and host in comfy_memory.LOCAL_HOSTS and self.now() - self.comfy_started > 300:
            home = Path("/opt/third_party/ComfyUI")
            argv = ["python", "main.py", "--listen", "0.0.0.0", "--port", port.split("/")[0] or "8188"]
            for extra in (home / "extra_model_paths.yaml", self.root / "scripts" / "comfy_video_paths.yaml"):
                argv += ["--extra-model-paths-config", str(extra)]
            self.comfy_spawn(argv, home)
            self.comfy_started = self.now()
            self.say("ComfyUI was not answering: started it again")
            self.alert("comfyui", "ComfyUI did not answer three checks in a row and was started again", "restart")
        return False

    # ------------------------------------------------------------------ the stories branch
    def refresh_stories(self) -> None:
        """Fetch the stories branch now and then. When it moved (somebody pushed new dialogue), the scripts built from the old text
        and not yet drawn are dropped, so they are built again from the new one. Episodes already drawn are left alone."""
        if self.now() - self.last_fetch < self.cfg.story_refresh_sec:
            return
        self.last_fetch = self.now()
        git = ["git", "-C", str(self.root)]
        try:
            self.runner.run([*git, "fetch", "origin", "stories"])
            head = self.runner.run([*git, "rev-parse", "origin/stories"]).strip()
        except CommandError:
            return
        if self.stories_head is not None and head != self.stories_head:
            # not yet rendered and not being worked on: its script (and a board drawn from the old dialogue) is stale. Pictures of
            # unchanged shots are kept (they are named by what they show), so only what changed is drawn again.
            stale = [e.number for e in self.statuses() if e.stage in ("scripted", "boarded") and not e.claims]
            for number in stale:
                folder = episode_dir(self.root, number)
                (folder / "script.json").unlink(missing_ok=True)
                (folder / "storyboard" / "storyboard.png").unlink(missing_ok=True)
                (folder / ".approved").unlink(missing_ok=True)
            self.say(f"stories branch updated ({head[:7]}): {len(stale)} built script(s) will be built again from it")
            self.check_due = True  # new dialogue: look at the next episodes again
        self.stories_head = head

    def run_preflight(self) -> None:
        """Check the next episodes from their stories alone. A finding on an episode close to its turn holds it (no GPU is spent
        on a story that will fail); when the story is fixed the hold this check made is lifted again."""
        if self.check is None or not (self.check_due or self.now() - self.last_check >= self.cfg.preflight_every_sec):
            return
        self.last_check, self.check_due = self.now(), False
        committed = committed_count(self.root)
        try:
            found = self.check(committed + 1, self.cfg.preflight_ahead).get("errors", {})
        except Exception as exc:  # noqa: BLE001 - a failing check must not stop the factory
            self.say(f"preflight could not run: {type(exc).__name__}: {exc}")
            return
        for n in range(committed + 1, committed + 1 + self.cfg.preflight_hold_ahead):
            folder, hold, errors = episode_dir(self.root, n), read_hold(self.root, n), found.get(str(n))
            untouched = not (folder / "storyboard" / "storyboard.png").exists() and not list(folder.glob(".*.claim"))
            if errors and not hold and untouched:
                self.hold(n, [preflight.HOLD_PREFIX + "; ".join(f"{e['code']}: {e['message']}" for e in errors)[:300]])
            elif not errors and hold and hold[0].startswith(preflight.HOLD_PREFIX):
                (folder / ".hold").unlink()
                self.say(f"ep{n} released: its story passes the preflight now")

    def restore(self) -> None:
        """After a restart, take back the failed-try counters and retry pauses that were saved (so a crash does not erase them)."""
        file = self.root / "data" / STATE_FILE
        if not file.exists():
            return
        saved = json.loads(file.read_text(encoding="utf-8"))
        self.tries = {str(k): int(v) for k, v in saved.get("tries", {}).items()}
        self.retry_at = {int(n): float(t) for n, t in saved.get("retry_at", {}).items() if float(t) > self.now()}

    # ------------------------------------------------------------------ taking over running work
    def live_jobs(self) -> set[tuple[str, int, Device]]:
        """(kind, episode, device) of every `vcu farm|storyboard output/ep_N` process that is running now."""
        try:
            out = self.runner.run(["pgrep", "-af", "vcu (farm|storyboard) "])
        except CommandError:  # pgrep exits 1 when nothing matches
            return set()
        found: set[tuple[str, int, Device]] = set()
        for line in out.splitlines():
            match = LIVE_JOB.search(line)
            if match:
                found.add(
                    (
                        "board" if match.group(1) == "storyboard" else "render",
                        int(match.group(2)),
                        "colab" if "colab" in line else "gpu",
                    )
                )
        return found

    def adopt(self) -> None:
        """At start: take over jobs that are already running (no second copy is started) and drop claims nobody holds."""
        live = self.live_jobs()
        for kind, episode, device in sorted(live, key=lambda j: j[1]):
            if self.jobs[device] is None:
                task = Task(kind, episode)  # type: ignore[arg-type]
                log = self.root / "output" / "factory_logs" / f"{kind}_{episode:03d}_{device}.log"
                watch = WatchHandle(lambda k=kind, e=episode, d=device: (k, e, d) in self.live_jobs())  # type: ignore[misc]
                self.jobs[device] = Job(task, device, watch, log, self.now())
                self.claim(task, True)
                self.say(f"[{device}] {kind} ep{episode} is already running: taken over")
        held = {(j.task.kind, j.task.episode) for j in self.jobs.values() if j}
        for folder in sorted((self.root / "output").glob("ep_*")) if (self.root / "output").exists() else []:
            for kind in ("board", "render"):
                claim = folder / f".{kind}.claim"
                if (
                    claim.exists()
                    and (kind, int(folder.name[3:])) not in held
                    and not final_video(self.root, int(folder.name[3:])).exists()
                ):
                    claim.unlink()
                    self.say(f"dropped a stale {kind} claim of {folder.name}")

    # ------------------------------------------------------------------ main loop
    def refresh_config(self) -> None:
        """Settings changed from the dashboard, the CLI or an AI take effect on the next tick."""
        self.base = self.base or self.cfg
        self.cfg = settings.effective(self.root, self.base)

    def spent_today(self) -> float:
        """Compute units used since local midnight (from the ledger of balance samples)."""
        local = time.localtime(self.now())
        midnight = time.mktime((local.tm_year, local.tm_mon, local.tm_mday, 0, 0, 0, 0, 0, -1))
        rows = colab.samples(self.root, midnight)
        return max(0.0, rows[0]["balance"] - rows[-1]["balance"]) if len(rows) > 1 else 0.0

    def guard_balance(self) -> None:
        """Stop spending compute units under the minimum balance or over the daily budget: no new Colab jobs, and the idle session is closed."""
        low = bool(self.colab_units) and self.colab_units.get("balance", 0.0) < self.cfg.colab_min_balance
        over = bool(self.cfg.colab_daily_budget) and self.spent_today() >= self.cfg.colab_daily_budget
        if low and not self.colab_paused:
            self.say(
                f"colab balance {self.colab_units.get('balance')} is under the minimum {self.cfg.colab_min_balance}: Colab lane stopped"
            )
            self.alert(
                "units",
                f"Colab balance {self.colab_units.get('balance')} is under {self.cfg.colab_min_balance}: the Colab lane stopped",
            )
        if over and not self.over_budget:
            self.say(
                f"the daily Colab budget of {self.cfg.colab_daily_budget} units is used: Colab lane stopped until tomorrow"
            )
            self.alert(
                "units",
                f"The daily Colab budget of {self.cfg.colab_daily_budget} units is used up: the Colab lane stops until tomorrow",
                "budget",
            )
        self.over_budget = over
        stopped = low or over
        self.colab_paused = stopped
        if stopped and self.jobs["colab"] is None and self.colab_up:
            try:
                self.runner.run(["vcu-colab", "stop", "-s", self.cfg.colab_session])
                self.colab_up = False
                self.say(f"colab session {self.cfg.colab_session} closed to keep the remaining units")
            except CommandError as exc:
                self.say(f"could not close colab session: {exc}")

    def renew_old_session(self) -> None:
        """Colab ends a session after about 24 hours, in the middle of a render if it can: close an old one between two jobs."""
        limit = self.cfg.colab_max_session_hours * 3600
        if not (limit and self.colab_up and self.colab_opened is not None and self.jobs["colab"] is None):
            return
        if self.now() - self.colab_opened > limit:
            try:
                self.runner.run(["vcu-colab", "stop", "-s", self.cfg.colab_session])
                self.colab_up, self.colab_opened = False, None
                self.say(
                    f"colab session {self.cfg.colab_session} is older than {self.cfg.colab_max_session_hours:.0f} hours: closed between jobs, rented anew for the next one"
                )
                self.alert("colab", "The Colab session was renewed before its 24-hour limit", "renew")
            except CommandError as exc:
                self.say(f"could not renew the old colab session: {exc}")

    def post_pending(self) -> None:
        """Post committed episodes to TikTok in story order (a few a day); a failed post is alerted and tried again later."""
        cfg = self.cfg
        if not cfg.tiktok_auto or self.now() < self.post_retry_at:
            return
        done = publish.posted(self.root)
        for episode in range(cfg.tiktok_from, committed_count(self.root) + 1):
            if episode in done:
                continue
            if publish.posted_today(self.root, self.now()) >= cfg.tiktok_daily_max:
                return
            video = final_video(self.root, episode)
            if not video.exists():
                continue
            script_file = episode_dir(self.root, episode) / "script.json"
            script = json.loads(script_file.read_text(encoding="utf-8")) if script_file.exists() else {}
            caption, tags = publish.caption_for(script, episode)
            cmd = ["vcu", "tiktok", "upload", "--video", str(video), "--caption", caption, "--hashtags", tags]
            try:
                self.runner.run([*cmd, "--public"] if cfg.tiktok_public else cmd)
            except CommandError as exc:
                self.post_retry_at = self.now() + 3600
                self.say(f"post ep{episode} failed: {exc}")
                self.alert("tiktok", f"Could not post ep{episode} to TikTok: {exc}", key="tiktok")
                return
            publish.record(self.root, episode, self.now())
            self.say(f"posted ep{episode} to TikTok ({'public' if cfg.tiktok_public else 'private'})")
            return  # one post per tick: an upload takes about half a minute and must not stall the lanes

    def check_posters(self) -> None:
        """A finished season wants its intro posters (`vcu poster`, GPU): tell a person once, and what is missing."""
        done = committed_count(self.root)
        season = season_of(done)
        if done == 0 or season_of(done + 1) == season:
            return  # no season has just ended
        name = f"season_{season:02d}"
        if (self.root / "output" / "posters" / name).exists():
            return
        config = self.root / "data" / "posters" / f"{name}.json"
        todo = (
            f"run `vcu poster --season {name}` when the GPU is free"
            if config.exists()
            else f"write data/posters/{name}.json, then `vcu poster --season {name}`"
        )
        self.alert("poster", f"Season {season} is finished: its posters are not made yet: {todo}", name)

    def check_drive(self) -> None:
        """Tell a person when the Drive copy (a host script) is late or an episode did not copy."""
        status = drive_status(self.root, self.now())
        if status["known"] and status["late"]:
            self.alert(
                "drive",
                f"Drive is behind: on Drive up to episode {status['delivered_to']} of {status['committed']} committed; not copied: {status['missing']}; report {status['age_sec'] // 60} min old",
                "drive",
            )

    def close_idle_colab(self, idle: bool) -> None:
        """An open Colab session costs units every hour, working or not: close it when the lane has had nothing to do for a while."""
        if not (idle and self.cfg.colab_idle_close_sec):
            self.colab_idle_since = None
            return
        self.colab_idle_since = self.colab_idle_since if self.colab_idle_since is not None else self.now()
        if self.colab_up and self.now() - self.colab_idle_since > self.cfg.colab_idle_close_sec:
            try:
                self.runner.run(["vcu-colab", "stop", "-s", self.cfg.colab_session])
                self.colab_up = False
                self.say(
                    f"colab session {self.cfg.colab_session} closed: nothing to do on it for {self.cfg.colab_idle_close_sec / 60:.0f} minutes"
                )
                self.alert(
                    "colab", "The Colab session was closed because it was idle (it is rented again when needed)", "idle"
                )
            except CommandError as exc:
                self.say(f"could not close the idle colab session: {exc}")

    def tick(self) -> None:
        self.refresh_config()
        self.forgive()
        self.reap()
        self.finish()
        self.keepalive()
        self.refresh_stories()
        self.run_preflight()
        self.guard_balance()
        orders.forget_committed(self.root, committed_count(self.root))
        if not self.paused():
            episodes = self.statuses()
            order, pins = orders.priority(self.root)
            blocked = {n for n, t in self.retry_at.items() if t > self.now()}
            for device in self.devices():
                if self.jobs[device] is None and not (device == "gpu" and not self.comfy_ready()):
                    free_colab = "colab" in self.devices() and self.jobs["colab"] is None
                    task = pick(device, episodes, self.cfg, blocked, order, pins, free_colab)
                    if task:
                        self.start(device, task)
                        episodes = self.statuses()
        self.close_idle_colab(self.cfg.colab and self.jobs["colab"] is None)
        self.renew_old_session()
        self.check_drive()
        self.check_posters()
        self.post_pending()
        self.save()

    def save(self) -> None:
        state = {
            "updated": self.now(),
            "paused": self.paused(),
            "committed": committed_count(self.root),
            "last_episode": self.cfg.last_episode,
            "colab_up": self.colab_up,
            "colab_units": self.colab_units,
            "colab_paused": self.colab_paused,
            "lanes": {
                d: ({"kind": j.task.kind, "episode": j.task.episode, "since": j.started} if j else None)
                for d, j in self.jobs.items()
            },
            "events": list(self.events)[-80:],
            "tries": self.tries,
            "retry_at": {str(n): t for n, t in self.retry_at.items()},
        }
        atomic_write_text(self.root / "data" / STATE_FILE, json.dumps(state, ensure_ascii=False, indent=1))

    def run(self, rounds: int | None = None, sleep: Callable[[float], None] = time.sleep) -> None:
        """Tick for ever (or `rounds` times, for tests)."""
        done = 0
        self.restore()
        self.adopt()
        while rounds is None or done < rounds:
            self.tick()
            done += 1
            sleep(self.cfg.tick_sec)
