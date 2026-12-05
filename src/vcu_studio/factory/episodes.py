"""Where an episode stands, read only from the files in its folder (so a restart loses nothing).

Folder `output/ep_NNN/`: script.json (built from the story) -> storyboard/storyboard.png -> clips -> ep_NNN_final.mp4 ->
qc/qc_report.json -> copied to Drive -> committed to the lore (`episode_count` in data/universe_state.json).
Markers a person or the factory leaves: `.approved`, `.hold` (JSON with the reasons), `.render.claim`, `.board.claim`.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

Stage = Literal["queued", "scripted", "boarded", "rendering", "rendered", "held", "delivered", "committed"]
SHORT_SEASONS = 3  # seasons 1-3 have 10 episodes, every later one 12


def season_of(episode: int) -> int:
    first_long = SHORT_SEASONS * 10
    return (episode - 1) // 10 + 1 if episode <= first_long else SHORT_SEASONS + 1 + (episode - first_long - 1) // 12


def episode_dir(root: Path, episode: int) -> Path:
    return root / "output" / f"ep_{episode:03d}"


def final_video(root: Path, episode: int) -> Path:
    return episode_dir(root, episode) / f"ep_{episode:03d}_final.mp4"


def committed_count(root: Path) -> int:
    file = root / "data" / "universe_state.json"
    return int(json.loads(file.read_text(encoding="utf-8"))["episode_count"]) if file.exists() else 0


@dataclass
class EpisodeStatus:
    number: int
    season: int
    stage: Stage
    title: str = ""
    clips: int = 0
    approved: bool = False
    hold: list[str] = field(default_factory=list)
    claims: list[str] = field(default_factory=list)
    board_age: float = 0.0  # seconds since the storyboard picture was made (0 when there is none)


def finished_video(root: Path, episode: int, settle_sec: float, now: Callable[[], float] = time.time) -> bool:
    """The farm may still be writing the file: it counts only once nothing touched it for `settle_sec`."""
    video = final_video(root, episode)
    return video.exists() and now() - video.stat().st_mtime > settle_sec


def read_hold(root: Path, episode: int) -> list[str]:
    file = episode_dir(root, episode) / ".hold"
    return list(json.loads(file.read_text(encoding="utf-8"))) if file.exists() else []


def scan(
    root: Path, episode: int, committed: int, settle_sec: float, now: Callable[[], float] = time.time
) -> EpisodeStatus:
    folder = episode_dir(root, episode)
    status = EpisodeStatus(number=episode, season=season_of(episode), stage="queued")
    if episode <= committed:
        status.stage = "committed"
    script = folder / "script.json"
    if script.exists():
        status.title = str(json.loads(script.read_text(encoding="utf-8")).get("title", ""))
    status.clips = len(list((folder / "tmp" / "i2v").glob("seg_*_*.mp4"))) if (folder / "tmp" / "i2v").exists() else 0
    status.approved = (folder / ".approved").exists()
    status.hold = read_hold(root, episode)
    status.claims = [kind for kind in ("board", "render") if (folder / f".{kind}.claim").exists()]
    sheet = folder / "storyboard" / "storyboard.png"
    status.board_age = max(0.0, now() - sheet.stat().st_mtime) if sheet.exists() else 0.0
    if status.stage == "committed":
        return status
    if status.hold:
        status.stage = "held"
    elif finished_video(root, episode, settle_sec, now):
        status.stage = "rendered"
    elif "render" in status.claims:
        status.stage = "rendering"
    elif (folder / "storyboard" / "storyboard.png").exists():
        status.stage = "boarded"
    elif script.exists():
        status.stage = "scripted"
    return status


def has_shots(root: Path, episode: int) -> bool:
    """Does the built script give every line a shot? (A raw copy of the story has none and must be built first.)"""
    file = episode_dir(root, episode) / "script.json"
    if not file.exists():
        return False
    script = json.loads(file.read_text(encoding="utf-8"))
    lines = [line for section in ("hook", "banter", "twist", "post_credit") for line in script.get(section, [])]
    return bool(lines) and all(line.get("shot") for line in lines)
