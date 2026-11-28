"""Shot planning: turns the TTS timeline into camera shots and guarantees the > 1 minute runtime."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from vcu_studio.core.duration_policy import DurationPolicy
from vcu_studio.core.models import WorldBible
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines.image_gen import keyframe_path
from vcu_studio.engines.tts_engine import TimelineEntry

ShotType = Literal["wide_establishing", "closeup_dynamic", "hold"]
SLOTS = {1: ["center"], 2: ["left", "right"], 3: ["left", "center", "right"]}
BASE_TAIL_SEC = 1.0


class Shot(BaseModel):
    index: int
    start: float
    end: float
    shot_type: ShotType
    image: str
    focus: tuple[float, float]
    zoom_from: float
    zoom_to: float
    speaker: str | None
    layer: str
    lip_clip: str | None


class ShotPlan(BaseModel):
    shots: list[Shot]
    total_sec: float
    extended_sec: float


def plan_shots(
    script: EpisodeScript,
    timeline: list[TimelineEntry],
    bible: WorldBible,
    policy: DurationPolicy,
    asset_exists: Callable[[str], bool],
    lip_clips: dict[int, Path],
) -> ShotPlan:
    location = next(loc for loc in bible.locations if loc.id == script.location_id)
    images = {c.id: c.image for c in bible.characters}
    slots = SLOTS[min(len(script.characters), 3)]
    order = {cid: n for n, cid in enumerate(script.characters)}
    lines = script.ordered_lines()
    shots: list[Shot] = []
    for i, entry in enumerate(timeline):
        end = timeline[i + 1].start if i + 1 < len(timeline) else entry.end + lines[entry.index][1].pause_after_sec
        if i == 0:
            shots.append(
                Shot(
                    index=i,
                    start=entry.start,
                    end=end,
                    shot_type="wide_establishing",
                    image=location.scene_image,
                    focus=(0.5, 0.5),
                    zoom_from=1.0,
                    zoom_to=1.06,
                    speaker=None,
                    layer=entry.layer,
                    lip_clip=None,
                )
            )
            continue
        slot = slots[order.get(entry.character_id, 0) % len(slots)]
        x1, y1, x2, y2 = location.character_crops[slot]
        keyframe = keyframe_path(location.id, entry.character_id)
        if asset_exists(keyframe):
            image, focus = keyframe, (0.5, 0.45)
        elif asset_exists(images[entry.character_id]):
            image, focus = images[entry.character_id], (0.5, 0.4)
        else:
            image, focus = location.scene_image, ((x1 + x2) / 2 / 1080, (y1 + y2) / 2 / 1920)
        clip = lip_clips.get(entry.index)
        shots.append(
            Shot(
                index=i,
                start=entry.start,
                end=end,
                shot_type="closeup_dynamic",
                image=image,
                focus=focus,
                zoom_from=1.0,
                zoom_to=1.06,
                speaker=entry.character_id,
                layer=entry.layer,
                lip_clip=str(clip) if clip is not None else None,
            )
        )
    content_end = shots[-1].end
    extension = policy.extension_needed(content_end + BASE_TAIL_SEC)
    total = content_end + BASE_TAIL_SEC + extension
    policy.check(total)
    shots.append(
        Shot(
            index=len(shots),
            start=content_end,
            end=total,
            shot_type="hold",
            image=location.scene_image,
            focus=(0.5, 0.5),
            zoom_from=1.0,
            zoom_to=1.04,
            speaker=None,
            layer="post_credit",
            lip_clip=None,
        )
    )
    return ShotPlan(shots=shots, total_sec=total, extended_sec=extension)
