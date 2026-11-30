"""Locked character model sheets, the way a 3D animation studio works.

Each character has ONE approved master (front view, neutral pose, grey studio backdrop). Once the director locks it
(`vcu assets lock <id>`), its sha256 goes to data/character_locks.json and it is never regenerated. Every other image
of that character (turnaround angles, expressions, hero gag pose, keyframes in Hương Trà) is derived from the master
with FLUX Kontext, so the identity stays fixed and videos are only assembled from these approved assets.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps
from pydantic import BaseModel

from vcu_studio.core.atomic import atomic_write_text

LOCK_FILE = "data/character_locks.json"

# Turnaround views; "front" is the master itself.
ANGLES: dict[str, str] = {
    "three_quarter_left": "three-quarter view, body turned 45 degrees towards the left side of the image",
    "profile_left": "full side profile view facing the left side of the image",
    "back": "back view, seen directly from behind",
    "three_quarter_right": "three-quarter view, body turned 45 degrees towards the right side of the image",
    "profile_right": "full side profile view facing the right side of the image",
    "low_angle_body": "low-angle view from knee height looking up at the standing character, body towards the camera",
    "high_angle_body": "high-angle view from above head height looking down at the standing character",
    "walk_cycle_side": "full side profile view facing the left side of the image, caught mid-stride while walking",
}
# Poses that replace the relaxed neutral A-pose of the turnaround prompt.
ANGLE_POSES: dict[str, str] = {"walk_cycle_side": "natural walking pose, one foot forward, arms swinging"}
EXPRESSIONS: dict[str, str] = {
    "happy": "happy, a big warm grin",
    "angry": "angry, a furious frown with bared teeth",
    "shocked": "shocked, jaw dropped and eyes popping wide",
    "smug": "smug, a sly half-smile with half-closed eyes",
    "sad": "sad, droopy teary eyes and a trembling lip",
    "embarrassed": "embarrassed, blushing cheeks and an awkward smile",
    "scared": "scared, trembling with eyes wide in fear",
    "laughing": "laughing out loud, eyes squeezed shut, mouth wide open",
    "thinking": "thinking, one eyebrow raised and a paw on the chin",
}

# Head close-ups from every side, so a shot can cut to the face from any camera position.
FACE_ANGLES: dict[str, str] = {
    "front": "facing the camera straight on",
    "three_quarter_left": "head turned 45 degrees towards the left side of the image, three-quarter view",
    "three_quarter_right": "head turned 45 degrees towards the right side of the image, three-quarter view",
    "profile_left": "head in full side profile facing the left side of the image",
    "profile_right": "head in full side profile facing the right side of the image",
}
# Mouth shapes (visemes) for lip-sync: the animator swaps them on the dialogue timeline.
VISEMES: dict[str, str] = {
    "closed": "mouth gently closed, lips together, neutral face",
    "a": "mouth wide open as when saying a long 'aaa' sound",
    "o": "lips rounded into a small 'o' shape as when saying 'ooo'",
    "e": "lips stretched wide showing the teeth as when saying 'eee'",
}
PART_GROUPS: dict[str, dict[str, str]] = {"angle": ANGLES, "expr": EXPRESSIONS, "face": FACE_ANGLES, "mouth": VISEMES}


class CharacterLockError(Exception):
    code = "CHARACTER_LOCK"


class CharacterLock(BaseModel):
    master: str
    sha256: str
    locked_at: str


def master_path(character_id: str) -> str:
    return f"assets/characters/{character_id}/model/master.png"


def part_path(character_id: str, kind: str, name: str) -> str:
    return f"assets/characters/{character_id}/model/{kind}_{name}.png"


def sheet_path(character_id: str) -> str:
    return f"assets/characters/{character_id}_sheet.png"


def expressions_path(character_id: str) -> str:
    return f"assets/characters/{character_id}_expressions.png"


def faces_path(character_id: str) -> str:
    return f"assets/characters/{character_id}_faces.png"


def manifest_path(character_id: str) -> str:
    return f"assets/characters/{character_id}/model/manifest.json"


def all_parts(character_id: str) -> list[tuple[str, str, str]]:
    """Every derived part of an actor pack as (group, name, path): angles, expressions, face angles, mouth shapes."""
    return [
        (group, name, part_path(character_id, group, name)) for group, names in PART_GROUPS.items() for name in names
    ]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_locks(root: Path) -> dict[str, CharacterLock]:
    path = root / LOCK_FILE
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {cid: CharacterLock(**entry) for cid, entry in data.items()}


def _save_locks(root: Path, locks: dict[str, CharacterLock]) -> None:
    data = {cid: lock.model_dump() for cid, lock in sorted(locks.items())}
    atomic_write_text(root / LOCK_FILE, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def is_locked(root: Path, character_id: str) -> bool:
    return character_id in load_locks(root)


def verify_lock(root: Path, character_id: str) -> CharacterLock:
    lock = load_locks(root).get(character_id)
    if lock is None:
        raise CharacterLockError(f"{character_id} is not locked: run `vcu assets lock {character_id}`")
    path = root / lock.master
    if not path.exists():
        raise CharacterLockError(f"locked master of {character_id} is missing: {lock.master}")
    if _sha256(path) != lock.sha256:
        raise CharacterLockError(
            f"master of {character_id} changed since it was locked ({lock.master}); restore it from git or "
            f"`vcu assets unlock {character_id}` to approve a new one"
        )
    return lock


def lock_character(root: Path, character_id: str, now: datetime) -> CharacterLock:
    locks = load_locks(root)
    if character_id in locks:
        return verify_lock(root, character_id)
    path = root / master_path(character_id)
    if not path.exists():
        raise CharacterLockError(
            f"no master for {character_id}: run `vcu assets generate --only masters --id {character_id}` first"
        )
    lock = CharacterLock(
        master=master_path(character_id), sha256=_sha256(path), locked_at=now.isoformat(timespec="seconds")
    )
    locks[character_id] = lock
    _save_locks(root, locks)
    return lock


def unlock_character(root: Path, character_id: str) -> bool:
    locks = load_locks(root)
    if locks.pop(character_id, None) is None:
        return False
    _save_locks(root, locks)
    return True


def grid(paths: list[Path], cols: int, cell: tuple[int, int], out: Path) -> Path:
    rows = -(-len(paths) // cols)
    canvas = Image.new("RGB", (cols * cell[0], rows * cell[1]), (214, 214, 214))
    for i, p in enumerate(paths):
        with Image.open(p) as im:
            tile = ImageOps.pad(im.convert("RGB"), cell, color=(214, 214, 214))  # keep the whole figure
        canvas.paste(tile, ((i % cols) * cell[0], (i // cols) * cell[1]))
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    return out


def compose_model_sheets(root: Path, character_id: str) -> list[Path]:
    """Assemble the turnaround (master + 5 angles, 3x2) and expression (3x3) sheets once all parts exist."""
    written: list[Path] = []
    turnaround = [root / master_path(character_id)] + [root / part_path(character_id, "angle", a) for a in ANGLES]
    if all(p.exists() for p in turnaround):
        written.append(grid(turnaround, 3, (360, 960), root / sheet_path(character_id)))
    faces = [root / part_path(character_id, "expr", e) for e in EXPRESSIONS]
    if all(p.exists() for p in faces):
        written.append(grid(faces, 3, (360, 360), root / expressions_path(character_id)))
    heads = [root / part_path(character_id, "face", f) for f in FACE_ANGLES]
    heads += [root / part_path(character_id, "mouth", m) for m in VISEMES]
    if all(p.exists() for p in heads):
        written.append(grid(heads, 3, (360, 360), root / faces_path(character_id)))
    return written


def write_manifest(root: Path, character_id: str) -> dict[str, Any]:
    """The AI actor's pack: which approved images exist, for the shot planner and lip-sync to pick from."""
    lock = load_locks(root).get(character_id)
    hero = f"assets/characters/{character_id}.png"
    manifest: dict[str, Any] = {
        "id": character_id,
        "master": master_path(character_id),
        "locked": lock.model_dump() if lock else None,
        "hero": hero if (root / hero).exists() else None,
    }
    missing = 0
    for group in PART_GROUPS:
        manifest[group] = {}
    for group, name, path in all_parts(character_id):
        if (root / path).exists():
            manifest[group][name] = path
        else:
            missing += 1
    manifest["missing"] = missing
    atomic_write_text(root / manifest_path(character_id), json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return manifest
