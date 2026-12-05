"""FactoryService: every action a person or an AI can take on the factory, in one place.

The dashboard buttons, the CLI and the MCP tools are thin shells over this class (like StudioService for the studio). Writes only
drop small command files in data/ and output/ep_N/ that the running factory reads on its next tick, and every write is
recorded in data/factory_audit.jsonl (who, what, with which arguments). It never uploads to TikTok, never touches character
masters and never writes the stories branch."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from vcu_studio.config import load_config
from vcu_studio.core.runner import CommandError, Runner
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines.colab_client import BINARY
from vcu_studio.engines.talk_video import plan_segments
from vcu_studio.engines.tts_engine import TimelineEntry
from vcu_studio.factory import colab, control, orders, preflight, retake, settings
from vcu_studio.factory.config import FactoryConfig
from vcu_studio.factory.episodes import committed_count, episode_dir, final_video, scan
from vcu_studio.factory.stories import StoryCatalog, StoryError

AUDIT_FILE = "factory_audit.jsonl"
JOB_LOG = re.compile(r"^(board|render)_\d{3}_(gpu|colab)\.log$")


class ServiceError(Exception):
    code = "FACTORY_REFUSED"


class FactoryService:
    def __init__(
        self,
        root: Path,
        catalog: StoryCatalog,
        runner: Runner,
        now: Callable[[], float] = time.time,
        connector: colab.ColabConnector | None = None,
    ) -> None:
        self.root, self.catalog, self.runner, self.now = root, catalog, runner, now
        self.connector = connector or colab.ColabConnector(runner, root, lambda: self.cfg.colab_session, now)
        self.usage_cache: tuple[float, dict[str, Any]] | None = None

    # ------------------------------------------------------------------ helpers
    @property
    def cfg(self) -> FactoryConfig:
        return settings.effective(self.root, load_config(self.root).factory)

    def audit(self, by: str, action: str, **args: Any) -> None:
        line = json.dumps({"time": self.now(), "by": by, "action": action, "args": args}, ensure_ascii=False)
        file = self.root / "data" / AUDIT_FILE
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open("a", encoding="utf-8") as out:
            out.write(line + "\n")

    def audit_log(self, limit: int = 50, episode: int | None = None) -> list[dict[str, Any]]:
        file = self.root / "data" / AUDIT_FILE
        rows = (
            [json.loads(x) for x in file.read_text(encoding="utf-8").splitlines() if x.strip()] if file.exists() else []
        )
        if episode is not None:
            rows = [r for r in rows if episode in (r["args"].get("episode"), *r["args"].get("episodes", []))]
        return rows[-limit:]

    # ------------------------------------------------------------------ reading
    def status(self) -> dict[str, Any]:
        return control.snapshot(self.root, self.cfg, self.now)

    def episode(self, number: int) -> dict[str, Any]:
        """Everything about one episode: stage, why it is held, which files exist."""
        folder = episode_dir(self.root, number)
        status = scan(self.root, number, committed_count(self.root), self.cfg.settle_sec, self.now)
        report = folder / "qc" / "qc_report.json"
        return {
            "episode": number,
            "season": status.season,
            "stage": status.stage,
            "title": status.title,
            "clips": status.clips,
            "hold": status.hold,
            "claims": status.claims,
            "approved": status.approved,
            "storyboard": (folder / "storyboard" / "storyboard.png").exists(),
            "video": final_video(self.root, number).exists(),
            "qc": json.loads(report.read_text(encoding="utf-8")) if report.exists() else None,
            "history": self.audit_log(20, number),
        }

    def story(self, number: int) -> dict[str, Any]:
        return control.story_preview(self.root, number, self.catalog)

    def preflight_report(self, episode: int | None = None) -> dict[str, Any]:
        """The last preflight (the factory runs it every 30 minutes and when the stories branch moves): all findings, or one episode's."""
        found = preflight.load(self.root)
        if episode is None or not found:
            return found
        key = str(episode)
        return {
            "episode": episode,
            "errors": found.get("errors", {}).get(key, []),
            "warnings": found.get("warnings", {}).get(key, []),
        }

    def storyboard_map(self, number: int) -> list[dict[str, Any]]:
        """What each picture of the contact sheet is: its number on the sheet, the script line and part ('line' or 'beat') to give to
        `retake` to draw it again, and who speaks. Empty until the storyboard has been drawn."""
        folder = episode_dir(self.root, number)
        script_file, timeline_file = folder / "script.json", folder / "tmp" / "tts.json"
        if not (script_file.exists() and timeline_file.exists()):
            return []
        script = EpisodeScript.model_validate_json(script_file.read_text(encoding="utf-8"))
        timeline = [TimelineEntry(**e) for e in json.loads(timeline_file.read_text(encoding="utf-8"))["timeline"]]
        plan = plan_segments(script, timeline, load_config(self.root).duration)
        owner: dict[int, tuple[int, str]] = {}
        for index, (_, line) in enumerate(script.ordered_lines()):
            if line.shot:
                owner[id(line.shot)] = (index, "line")
            if line.beat and line.beat.shot:
                owner[id(line.beat.shot)] = (index, "beat")
        return [
            {
                "picture": seg.index,
                "line": owner[id(seg.shot)][0],
                "part": owner[id(seg.shot)][1],
                "speaker": seg.speaker,
            }
            for seg in plan.segments
            if seg.shot is not None and id(seg.shot) in owner
        ]

    def job_logs(self) -> list[str]:
        """Names of the job logs (newest first): output/factory_logs/<board|render>_<episode>_<gpu|colab>.log."""
        folder = self.root / "output" / "factory_logs"
        files = (
            sorted(
                (p for p in folder.glob("*.log") if JOB_LOG.match(p.name)),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if folder.exists()
            else []
        )
        return [p.name for p in files[:40]]

    def job_log(self, name: str, lines: int = 80) -> str:
        """The last lines of one job log; only the names above are readable (no path can be given)."""
        file = self.root / "output" / "factory_logs" / name
        if not JOB_LOG.match(name) or not file.exists():
            raise ServiceError(f"no such job log: {name}")
        return "\n".join(file.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])

    def storyboard_path(self, number: int) -> Path | None:
        path = episode_dir(self.root, number) / "storyboard" / "storyboard.png"
        return path if path.exists() else None

    def frames(self, number: int, clip: str | None = None) -> list[Path]:
        """Sampled frames the QC kept for the clips of an episode (all of them, or the ones of one clip)."""
        folder = episode_dir(self.root, number) / "qc"
        return sorted(
            p for p in folder.glob("seg_*.png") if clip is None or p.name.startswith(clip.removesuffix(".mp4"))
        )

    # ------------------------------------------------------------------ producing
    def produce(
        self,
        by: str,
        episodes: list[int] | None = None,
        season: int | None = None,
        until: int | None = None,
        device: str = "auto",
    ) -> dict[str, Any]:
        """Order episodes to be made first: a list, a whole season, or everything not yet committed up to `until`."""
        committed = committed_count(self.root)
        if season is not None:
            episodes = orders.season_episodes(season, self.catalog.episodes()[-1] if self.catalog.episodes() else 0)
        elif until is not None:
            episodes = list(range(committed + 1, until + 1))
        episodes = [n for n in (episodes or []) if n > committed]
        try:
            available = set(self.catalog.episodes())
            missing = [n for n in episodes if n not in available]
            if missing:
                raise ServiceError(f"no script on the stories branch for episode(s) {missing}")
            order = orders.add(self.root, episodes, by, device, self.now())
        except (StoryError, orders.OrderError) as exc:
            raise ServiceError(str(exc)) from exc
        self.audit(by, "produce", episodes=order["episodes"], device=device)
        return order

    def cancel(self, by: str, episode: int) -> bool:
        found = orders.cancel(self.root, episode)
        self.audit(by, "cancel", episode=episode, found=found)
        return found

    def pause(self, by: str, paused: bool) -> None:
        control.set_paused(self.root, paused)
        self.audit(by, "pause" if paused else "resume")

    def approve(self, by: str, episode: int) -> None:
        control.approve(self.root, episode)
        self.audit(by, "approve", episode=episode)

    def hold(self, by: str, episode: int, reason: str) -> None:
        control.put_hold(self.root, episode, reason)
        self.audit(by, "hold", episode=episode, reason=reason)

    def release(self, by: str, episode: int) -> bool:
        released = control.release(self.root, episode)
        self.audit(by, "release", episode=episode, released=released)
        return released

    def retake(
        self, by: str, episode: int, line: int, part: str = "line", staging: str | None = None
    ) -> dict[str, Any]:
        try:
            done = retake.retake(self.root, episode, line, part, staging)
        except retake.RetakeError as exc:
            raise ServiceError(str(exc)) from exc
        self.audit(by, "retake", **done)
        return done

    def set_action(self, by: str, episode: int, line: int, action: str) -> dict[str, Any]:
        try:
            done = retake.set_action(self.root, episode, line, action)
        except retake.RetakeError as exc:
            raise ServiceError(str(exc)) from exc
        self.audit(by, "set_action", episode=done["episode"], line=done["line"], text=done["action"])
        return done

    def set_setting(self, by: str, key: str, value: Any) -> dict[str, Any]:
        try:
            config = settings.set_value(self.root, load_config(self.root).factory, key, value)
        except settings.SettingsError as exc:
            raise ServiceError(str(exc)) from exc
        self.audit(by, "set", key=key, value=value)
        return {key: getattr(config, key)}

    # ------------------------------------------------------------------ Colab
    def colab_usage(self, refresh_sec: float = 30.0) -> dict[str, Any]:
        """Compute units: balance, rate, spent today, hours and episodes left, history (read from Colab at most every 30 s)."""
        if self.usage_cache and self.now() - self.usage_cache[0] < refresh_sec:
            return self.usage_cache[1]
        try:
            read = colab.parse_usage(self.runner.run([BINARY, "usage"]))
        except CommandError:
            read = {}
        if "balance" not in read:
            return {"available": False, "balance": None, "rate": None, "history": []}
        now = self.now()
        colab.record(self.root, read["balance"], read.get("rate", 0.0), committed_count(self.root), now)
        report = {
            "available": True,
            **colab.analyse(self.root, read["balance"], read.get("rate", 0.0), now, self.cfg.colab_min_balance),
        }
        self.usage_cache = (now, report)
        return report

    def colab_status(self) -> dict[str, Any]:
        """The connection card: what the connector is doing, whether a session exists, and the units."""
        state = self.connector.status()
        hardware = self.connector.hardware(self.connector.listed())
        if hardware and state["state"] in ("idle", "failed"):
            state = {**state, "state": "ready", "hardware": hardware, "message": f"Đã có phiên {hardware} đang mở."}
        return {**state, "session": self.cfg.colab_session, "up": bool(hardware), "usage": self.colab_usage()}

    def colab_connect(self, by: str, gpu: str | None = None) -> dict[str, Any]:
        """Press Connect: ask Google for a GPU session in the background (watch `colab_status`). Refused below the minimum balance."""
        chosen = (gpu or self.cfg.colab_gpu).upper()
        usage = self.colab_usage(0)
        if usage.get("available") and usage["balance"] < self.cfg.colab_min_balance:
            raise ServiceError(f"only {usage['balance']} units left, under the minimum {self.cfg.colab_min_balance}")
        try:
            state = self.connector.start(chosen)
        except colab.ColabError as exc:
            raise ServiceError(str(exc)) from exc
        self.set_setting(by, "colab_gpu", chosen)
        self.audit(by, "colab_connect", gpu=chosen)
        return state

    def colab_cancel(self, by: str) -> None:
        self.connector.cancel()
        self.audit(by, "colab_cancel")

    def colab_stop(self, by: str) -> bool:
        """Close the kept Colab session now (it stops costing units). The factory rents it again when it needs it."""
        stopped = self.connector.disconnect()
        self.audit(by, "colab_stop", session=self.cfg.colab_session, stopped=stopped)
        return stopped

    def settings_view(self) -> dict[str, Any]:
        cfg = self.cfg
        return {key: getattr(cfg, key) for key in settings.EDITABLE} | {"colab_session": cfg.colab_session}
