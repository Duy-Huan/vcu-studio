"""Multi-angle coverage of each Hương Trà location, the way a film crew shoots a set from several camera set-ups.

The scene master (assets/scenes/<id>.png) is the wide establishing shot. Every other camera angle is edited from it
with Qwen-Image-Edit and a camera-pose LoRA, so the same trees, houses and road appear from the ground, from the reverse side, from either flank...
They live in assets/scenes/<id>/<angle>.png with a contact sheet and a manifest, like an AI actor's pack, and the
shot director cuts to them (each with its own push-in / pull-out move) to keep a 60-90 s video visually varied.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.engines.character_model import grid

ANGLES: dict[str, str] = {
    "low_angle": "a low view from knee height right next to the main spot of this place: its main objects large in the "
    "foreground, trees and roofs towering above",
    "reverse": "the view in the opposite direction: what you see after turning around at the main spot, looking away "
    "along the path or open space of this place",
    "side_left": "the view to the left: walking up to the buildings or features on the left side and facing them "
    "straight on",
    "side_right": "the view to the right: standing beside the features on the right side and looking across the place "
    "from there",
    "medium": "a much closer view of the main spot of this place: its main objects fill the middle of the picture, the "
    "background softly out of focus",
    "high_angle": "a high view from above the main spot of this place, looking down at the ground, the layout of the "
    "paths, tables and buildings clearly readable from above",
    "close_detail": "a close-up of the most characteristic prop or corner of this place, filling the picture, the "
    "surroundings softly out of focus behind it",
    "wide_dolly": "a wide view pulled far back from the main spot of this place, the whole place and its surroundings "
    "visible with open space in the foreground",
}
# Camera positions in the exact prompt format of the multiple-angles LoRA: <sks> azimuth elevation distance.
POSES: dict[str, str] = {
    "low_angle": "<sks> front-right quarter view low-angle shot medium shot",
    "reverse": "<sks> back-right quarter view eye-level shot wide shot",
    "side_left": "<sks> left side view eye-level shot wide shot",
    "side_right": "<sks> right side view eye-level shot wide shot",
    "medium": "<sks> front-left quarter view eye-level shot medium shot",
    "high_angle": "<sks> front view high-angle shot wide shot",
    "close_detail": "<sks> front-left quarter view eye-level shot close-up",
    "wide_dolly": "<sks> front view eye-level shot wide shot",
}


class CameraMove(BaseModel):
    zoom_from: float
    zoom_to: float
    focus: tuple[float, float]


CAMERA_MOVES: dict[str, CameraMove] = {
    "low_angle": CameraMove(zoom_from=1.0, zoom_to=1.14, focus=(0.5, 0.4)),  # dolly push-in, looming
    "reverse": CameraMove(zoom_from=1.08, zoom_to=1.0, focus=(0.5, 0.5)),
    "side_left": CameraMove(zoom_from=1.0, zoom_to=1.08, focus=(0.35, 0.5)),
    "side_right": CameraMove(zoom_from=1.0, zoom_to=1.08, focus=(0.65, 0.5)),
    "medium": CameraMove(zoom_from=1.0, zoom_to=1.1, focus=(0.5, 0.55)),
    "high_angle": CameraMove(zoom_from=1.0, zoom_to=1.1, focus=(0.5, 0.6)),  # slow crane-down feel
    "close_detail": CameraMove(zoom_from=1.0, zoom_to=1.16, focus=(0.5, 0.5)),
    "wide_dolly": CameraMove(zoom_from=1.12, zoom_to=1.0, focus=(0.5, 0.5)),  # dolly out
}


def angle_path(location_id: str, angle: str) -> str:
    return f"assets/scenes/{location_id}/{angle}.png"


def sheet_path(location_id: str) -> str:
    return f"assets/scenes/{location_id}/sheet.png"


def manifest_path(location_id: str) -> str:
    return f"assets/scenes/{location_id}/manifest.json"


def available_angles(location_id: str, exists: Callable[[str], bool]) -> list[str]:
    return [a for a in ANGLES if exists(angle_path(location_id, a))]


def compose_angle_sheet(root: Path, location_id: str, master: str) -> Path | None:
    """3x3 contact sheet (master + 8 angles) once every angle exists."""
    paths = [root / master] + [root / angle_path(location_id, a) for a in ANGLES]
    if not all(p.exists() for p in paths):
        return None
    return grid(paths, 3, (360, 640), root / sheet_path(location_id))


def write_manifest(root: Path, location_id: str, master: str) -> dict[str, Any]:
    angles = {a: angle_path(location_id, a) for a in ANGLES if (root / angle_path(location_id, a)).exists()}
    manifest: dict[str, Any] = {
        "id": location_id,
        "master": master,
        "angles": angles,
        "missing": len(ANGLES) - len(angles),
    }
    atomic_write_text(root / manifest_path(location_id), json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return manifest
