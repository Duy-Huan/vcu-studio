"""Shot planning: turns the TTS timeline into camera shots and guarantees the > 1 minute runtime.

When a location has its multi-angle coverage (assets/scenes/<id>/<angle>.png), each new act (twist, post-credit)
opens on a short cutaway to another camera set-up while the line plays as voice-over, then cuts back to the speaker
with the lip clip resumed at the right moment; the padded tail cycles through the angles with moving cameras.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from vcu_studio.core.duration_policy import DurationPolicy
from vcu_studio.core.models import WorldBible
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines import scene_angles as sa
from vcu_studio.engines.image_gen import keyframe_path
from vcu_studio.engines.tts_engine import TimelineEntry

ShotType = Literal["wide_establishing", "closeup_dynamic", "cutaway", "hold", "ensemble"]
SLOTS = {1: ["center"], 2: ["left", "right"], 3: ["left", "center", "right"]}
BASE_TAIL_SEC = 1.0
CUTAWAY_SEC = 1.5  # voice-over over another camera angle at the start of a new act
MIN_SPLIT_SEC = 3.5  # a line shorter than this stays on the speaker
HOLD_CHUNK_SEC = 4.0  # the tail changes camera angle at least this often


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
    clip_offset: float = 0.0  # seconds into lip_clip where this shot starts (after a cutaway)


class ShotPlan(BaseModel):
    shots: list[Shot]
    total_sec: float
    extended_sec: float


def _angle_shot(index: int, start: float, end: float, kind: ShotType, image: str, angle: str, layer: str) -> Shot:
    move = sa.CAMERA_MOVES[angle]
    return Shot(
        index=index,
        start=start,
        end=end,
        shot_type=kind,
        image=image,
        focus=move.focus,
        zoom_from=move.zoom_from,
        zoom_to=move.zoom_to,
        speaker=None,
        layer=layer,
        lip_clip=None,
    )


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
    angles = sa.available_angles(location.id, asset_exists)
    turn = 0  # rotates through the angles so no set-up repeats back to back

    def next_angle() -> str:
        nonlocal turn
        angle = angles[turn % len(angles)]
        turn += 1
        return angle

    shots: list[Shot] = []
    for i, entry in enumerate(timeline):
        end = timeline[i + 1].start if i + 1 < len(timeline) else entry.end + lines[entry.index][1].pause_after_sec
        if i == 0:
            shots.append(
                Shot(
                    index=0,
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
        start, offset = entry.start, 0.0
        new_act = entry.layer != timeline[i - 1].layer and shots[-1].shot_type == "closeup_dynamic"
        if angles and new_act and end - start >= MIN_SPLIT_SEC:
            angle = next_angle()
            image = sa.angle_path(location.id, angle)
            shots.append(_angle_shot(len(shots), start, start + CUTAWAY_SEC, "cutaway", image, angle, entry.layer))
            start, offset = start + CUTAWAY_SEC, CUTAWAY_SEC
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
                index=len(shots),
                start=start,
                end=end,
                shot_type="closeup_dynamic",
                image=image,
                focus=focus,
                zoom_from=1.0,
                zoom_to=1.06,
                speaker=entry.character_id,
                layer=entry.layer,
                lip_clip=str(clip) if clip is not None else None,
                clip_offset=offset if clip is not None else 0.0,
            )
        )
    content_end = shots[-1].end
    extension = policy.extension_needed(content_end + BASE_TAIL_SEC)
    total = content_end + BASE_TAIL_SEC + extension
    policy.check(total)
    if not angles:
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
    chunks = math.ceil((total - content_end) / HOLD_CHUNK_SEC - 1e-9)
    step = (total - content_end) / chunks
    for n in range(chunks):
        angle = next_angle()
        a, b = content_end + n * step, total if n == chunks - 1 else content_end + (n + 1) * step
        shots.append(_angle_shot(len(shots), a, b, "hold", sa.angle_path(location.id, angle), angle, "post_credit"))
    return ShotPlan(shots=shots, total_sec=total, extended_sec=extension)
