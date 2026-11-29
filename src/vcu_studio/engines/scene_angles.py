"""Multi-angle coverage of each Hương Trà location, the way a film crew shoots a set from several camera set-ups.

The scene master (assets/scenes/<id>.png) is the wide establishing shot. Every other camera angle is edited from it
with FLUX Kontext, so the same trees, houses and road appear from the ground, from the reverse side, from either flank...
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
    "low_angle": "very low camera placed 30 centimetres above the ground and tilted upward, the foreground furniture "
    "looming large and seen from below its top, trees and roofs towering against the sky",
    "reverse": "reverse shot: the camera turned around 180 degrees, looking back the other way from the middle of the "
    "place towards where the original camera stood",
    "side_left": "view from the left side of the place, the camera moved 90 degrees around to the left",
    "side_right": "view from the right side of the place, the camera moved 90 degrees around to the right",
    "medium": "closer medium shot, the camera moved forward into the centre of the place at eye level",
}
# Set-ups that face the gate's name board, so it is repainted with the exact "HƯƠNG TRÀ".
SIGN_ANGLES = ("low_angle", "medium")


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
    """3x2 contact sheet (master + 5 angles) once every angle exists."""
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
