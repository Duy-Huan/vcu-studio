"""What a person (CLI or dashboard) can see and do: progress snapshot, story preview, pause, approve, release."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from vcu_studio.factory.config import FactoryConfig
from vcu_studio.factory.engine import PAUSE_FILE, STATE_FILE
from vcu_studio.factory.episodes import committed_count, episode_dir, final_video, scan, season_of
from vcu_studio.factory.stories import StoryCatalog

WINDOW = 36  # episodes after the last committed one shown in the queue
SECTIONS = ("hook", "banter", "twist", "post_credit")


def set_paused(root: Path, paused: bool) -> None:
    file = root / "data" / PAUSE_FILE
    if paused:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("", encoding="utf-8")
    else:
        file.unlink(missing_ok=True)


def approve(root: Path, episode: int) -> None:
    folder = episode_dir(root, episode)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ".approved").write_text("", encoding="utf-8")


def release(root: Path, episode: int) -> bool:
    """Let a held episode go on (the factory retries it). False if it was not held."""
    folder = episode_dir(root, episode)
    held = (folder / ".hold").exists()
    (folder / ".hold").unlink(missing_ok=True)
    if held:
        (folder / ".reviewed").write_text(
            "", encoding="utf-8"
        )  # somebody looked: the quality gate will not hold it for the same clips
    return held


def put_hold(root: Path, episode: int, reason: str) -> None:
    folder = episode_dir(root, episode)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ".hold").write_text(json.dumps([reason], ensure_ascii=False), encoding="utf-8")
    (folder / ".reviewed").unlink(missing_ok=True)


def seasons(committed: int, last: int) -> list[dict[str, int]]:
    """Progress per season: how many of its episodes are committed."""
    table: dict[int, dict[str, int]] = {}
    for n in range(1, last + 1):
        row = table.setdefault(season_of(n), {"season": season_of(n), "total": 0, "committed": 0})
        row["total"] += 1
        row["committed"] += n <= committed
    return list(table.values())


def snapshot(root: Path, cfg: FactoryConfig, now: Callable[[], float] | None = None) -> dict[str, Any]:
    now = now or time.time
    state_file = root / "data" / STATE_FILE
    state: dict[str, Any] = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}
    committed = committed_count(root)
    queue = []
    for n in range(committed + 1, min(committed + WINDOW, cfg.last_episode) + 1):
        status = scan(root, n, committed, cfg.settle_sec, now)
        row = asdict(status)
        row["board"] = (episode_dir(root, n) / "storyboard" / "storyboard.png").exists()
        row["video"] = final_video(root, n).exists()
        queue.append(row)
    alive = bool(state) and now() - float(state.get("updated", 0)) < max(60.0, cfg.tick_sec * 4)
    return {
        "factory_running": alive,
        "paused": (root / "data" / PAUSE_FILE).exists(),
        "committed": committed,
        "last_episode": cfg.last_episode,
        "lanes": state.get("lanes", {}),
        "colab_up": state.get("colab_up"),
        "colab_units": state.get("colab_units", {}),
        "events": state.get("events", []),
        "seasons": seasons(committed, cfg.last_episode),
        "queue": queue,
        "held": [q["number"] for q in queue if q["stage"] == "held"],
        "review_boards": cfg.review_boards,
    }


def story_preview(root: Path, episode: int, catalog: StoryCatalog) -> dict[str, Any]:
    """The script of an episode to read before it is drawn: the built one if it exists, else the story branch's."""
    built = episode_dir(root, episode) / "script.json"
    source = "output" if built.exists() else "stories"
    story: dict[str, Any] = json.loads(built.read_text(encoding="utf-8")) if built.exists() else catalog.load(episode)
    return {
        "episode": episode,
        "season": season_of(episode),
        "source": source,
        "title": story.get("title", ""),
        "caption": story.get("caption", ""),
        "location": story.get("location_id", ""),
        "new_setup": story.get("new_setup", ""),
        "pays_off": story.get("pays_off_setup_id"),
        "lines": [
            {
                "index": i,
                "section": section,
                "speaker": line.get("character_id", ""),
                "text": line.get("text", ""),
                "action": line.get("action", ""),
                "beat": (line.get("beat") or {}).get("description", ""),
                "shot": bool(line.get("shot")),
            }
            for i, (section, line) in enumerate((s, x) for s in SECTIONS for x in story.get(s, []))
        ],
    }
