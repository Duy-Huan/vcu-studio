"""Post delivered episodes to TikTok: in story order, with the caption of the script, a few a day.

The AI-generated label is always on (the uploader sets it). Public posting is only used when `tiktok_public` is switched on
explicitly; otherwise every post is private."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.factory.episodes import season_of

POSTED_FILE = "tiktok_posted.json"
TAGS = ("#AnhEmVuonCua", "#chamBiem", "#hoathinh3D")
MAX_CAPTION = 150
DAY = 86_400.0


def posted(root: Path) -> dict[int, float]:
    file = root / "data" / POSTED_FILE
    raw = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
    return {int(k): float(v) for k, v in raw.items()}


def posted_today(root: Path, now: float) -> int:
    return sum(1 for when in posted(root).values() if now - when < DAY)


def record(root: Path, episode: int, now: float) -> None:
    done = posted(root)
    done[episode] = now
    atomic_write_text(root / "data" / POSTED_FILE, json.dumps({str(k): v for k, v in sorted(done.items())}))


def caption_for(script: dict[str, Any], episode: int | None = None) -> tuple[str, str]:
    """(caption, hashtags) of an episode: what the script says, else the channel's usual "[Hồi 02] [Tập 20] Title" and its hashtags."""
    title = str(script.get("title") or "Anh em Vườn Cừa").strip()
    if episode is not None:
        title = f"[Hồi {season_of(episode):02d}] [Tập {episode}] {title}"
    caption = str(script.get("caption") or title).strip()[:MAX_CAPTION]
    tags = [t if t.startswith("#") else f"#{t}" for t in script.get("hashtags") or []]
    tags = [re.sub(r"\s+", "", t) for t in tags] or list(TAGS)
    return caption, " ".join(tags)
