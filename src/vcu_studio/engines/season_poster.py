"""Season posters for the channel intro (GTA loading-screen style), composed from the locked masters.

Each season has `data/posters/<season>.json` (3-4 posters: a place, 2-4 characters, an action). A poster is a
Qwen-Image-Edit picture from the masters (or a wardrobe outfit) and the real location; characters beyond the second are
added in further passes, the way storyboard keyframes are. Pictures go to `output/posters/<season>/` and, when asked,
are copied to a second folder (the Drive). Posters carry no text: titles are laid over them afterwards.
"""

from __future__ import annotations

import json
import re
import shutil
import zlib
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, Field, ValidationError

from vcu_studio.core.models import WorldBible
from vcu_studio.engines import storyboard as sb
from vcu_studio.engines.image_gen import CameraModels, appearance_of

STYLE = (
    "Grand Theft Auto loading-screen poster illustration: bold stylised digital painting with thick clean outlines, "
    "saturated graphic colours, dramatic sunset sky, slight halftone texture, characters posed confidently and "
    "overlapping in a tight heroic group facing the viewer, vertical 9:16 poster composition, the real place of "
    "Picture 3 as the painted backdrop."
)
KEEP = "Keep every character's face, species, fur and clothes exactly as in their own picture. No text, no letters, no logos."
ORDINALS = ("first", "second")
SEASON = re.compile(r"season_\d{2}")


class PosterError(Exception):
    code = "POSTER_INVALID"


class PosterSpec(BaseModel):
    name: str
    location_id: str
    cast: list[str] = Field(min_length=2, max_length=4)
    outfit: str | None = None
    scene: str


class PictureClient(Protocol):
    def upload(self, path: Path, name: str) -> str: ...
    def run(self, workflow: dict[str, Any]) -> bytes: ...


def load_specs(root: Path, season: str) -> list[PosterSpec]:
    file = root / "data" / "posters" / f"{season}.json"
    if not SEASON.fullmatch(season) or not file.exists():
        raise PosterError(f"no poster list for {season!r} (expected data/posters/season_NN.json)")
    try:
        return [PosterSpec.model_validate(item) for item in json.loads(file.read_text("utf-8"))]
    except ValidationError as exc:
        raise PosterError(f"{file}: {exc}") from exc


def _reference(root: Path, character_id: str, outfit: str | None) -> Path:
    if outfit:
        dressed = root / "assets" / "wardrobe" / "outfits" / character_id / f"{outfit}.png"
        if dressed.exists():
            return dressed
    return root / "assets" / "characters" / character_id / "model" / "master.png"


def _first_prompt(spec: PosterSpec, who: dict[str, str]) -> str:
    figures = " ".join(
        f"The character of Picture {n} ({who[cid]}) is the {ORDINALS[n - 1]} figure."
        for n, cid in enumerate(spec.cast[:2], start=1)
    )
    return f"{STYLE} {figures} Action: {spec.scene}. {KEEP}"


def _add_prompt(look: str) -> str:
    return (
        f"Add the character of Picture 2 ({look}) into the group of Picture 1 at the right side, same poster style, "
        f"same backdrop, same light. {KEEP} Each character appears exactly once."
    )


def _check(spec: PosterSpec, bible: WorldBible, root: Path) -> None:
    known = {c.id for c in bible.characters}
    if unknown := [c for c in spec.cast if c not in known]:
        raise PosterError(f"poster {spec.name}: unknown characters {unknown}")
    if spec.location_id not in {loc.id for loc in bible.locations}:
        raise PosterError(f"poster {spec.name}: unknown location {spec.location_id}")
    for cid in spec.cast:
        if not _reference(root, cid, spec.outfit).exists():
            raise PosterError(f"poster {spec.name}: no locked master for {cid}")


def _look(bible: WorldBible, character_id: str) -> str:
    species = sb.without_clothes(appearance_of(next(c for c in bible.characters if c.id == character_id)))
    return f"{species}, wearing exactly the clothes shown in its picture, absolutely not a human"


def generate(
    root: Path,
    season: str,
    specs: list[PosterSpec],
    bible: WorldBible,
    client: PictureClient,
    copy_to: Path | None = None,
    models: CameraModels | None = None,
) -> list[Path]:
    """Make every poster that does not exist yet (an approved one is never redrawn); returns all poster files."""
    models = models or CameraModels()
    for spec in specs:
        _check(spec, bible, root)
    out_dir = root / "output" / "posters" / season
    tmp = out_dir.parent / ".tmp"
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp.mkdir(exist_ok=True)

    def run(pictures: list[Path], prompt: str, seed: int) -> bytes:
        names = [
            client.upload(p, f"poster_{i}_{zlib.crc32(str(p).encode()):08x}_{p.name}") for i, p in enumerate(pictures)
        ]
        return client.run(sb.keyframe_workflow(names, prompt, seed, models))

    made: list[Path] = []
    for spec in specs:
        poster = out_dir / f"{season}_{spec.name}.png"
        made.append(poster)
        if poster.exists():
            continue
        seed = zlib.crc32(f"{season}{spec.name}".encode()) % 2**31
        who = {cid: _look(bible, cid) for cid in spec.cast}
        scene = root / next(loc for loc in bible.locations if loc.id == spec.location_id).scene_image
        pictures = [_reference(root, cid, spec.outfit) for cid in spec.cast[:2]] + [scene]
        current = tmp / f"{season}_{spec.name}_0.png"
        current.write_bytes(run(pictures, _first_prompt(spec, who), seed))
        for step, cid in enumerate(spec.cast[2:], start=1):
            nxt = tmp / f"{season}_{spec.name}_{step}.png"
            nxt.write_bytes(run([current, _reference(root, cid, spec.outfit)], _add_prompt(who[cid]), seed + step))
            current = nxt
        shutil.copy(current, poster)
    if copy_to is not None:
        copy_to.mkdir(parents=True, exist_ok=True)
        for poster in made:
            shutil.copy2(poster, copy_to / poster.name)
    return made
