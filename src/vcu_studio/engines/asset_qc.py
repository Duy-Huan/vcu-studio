"""Automatic quality gates for generated assets.

A generated camera angle must be a real picture (not blank) and must still show the same place as its master:
the colour palette of the angle has to overlap the palette of the master. Failed angles are re-rolled with a new seed
by `generate_assets`; the director still looks at the contact sheets before an asset is accepted.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageStat
from pydantic import BaseModel

from vcu_studio.core.models import WorldBible
from vcu_studio.engines import character_model as cm
from vcu_studio.engines import scene_angles as sa

BLANK_MEAN_MIN = 8.0
BLANK_STDDEV_MIN = 3.0
MIN_PALETTE_MATCH = 0.30
THUMB = (96, 96)
BINS = 4  # per channel -> 64 palette buckets


def blank_problem(path: Path) -> str | None:
    with Image.open(path) as img:
        stat = ImageStat.Stat(img.convert("L"))
    mean, std = stat.mean[0], stat.stddev[0]
    if mean < BLANK_MEAN_MIN or std < BLANK_STDDEV_MIN:
        return f"blank image (mean={mean:.1f}, std={std:.1f})"
    return None


def _palette(path: Path) -> list[float]:
    with Image.open(path) as img:
        raw = img.convert("RGB").resize(THUMB).tobytes()
    step = 256 // BINS
    counts = [0] * BINS**3
    for i in range(0, len(raw), 3):
        counts[(raw[i] // step) * BINS * BINS + (raw[i + 1] // step) * BINS + (raw[i + 2] // step)] += 1
    total = float(sum(counts))
    return [c / total for c in counts]


def palette_similarity(a: Path, b: Path) -> float:
    """Histogram intersection of the two colour palettes: 1.0 identical, 0.0 nothing in common."""
    return sum(min(x, y) for x, y in zip(_palette(a), _palette(b), strict=True))


def angle_problem(angle: Path, master: Path) -> str | None:
    problem = blank_problem(angle)
    if problem:
        return problem
    similarity = palette_similarity(angle, master)
    if similarity < MIN_PALETTE_MATCH:
        return f"angle drifted from its master (palette match {similarity:.2f} < {MIN_PALETTE_MATCH})"
    return None


class AssetCoverage(BaseModel):
    character_images: int
    character_expected: int
    scene_images: int
    scene_expected: int
    missing: list[str]
    blank: list[str]

    @property
    def complete(self) -> bool:
        return not self.missing and not self.blank


def coverage_report(root: Path, bible: WorldBible) -> AssetCoverage:
    """Every character needs master + hero + all actor-pack parts; every location its master + all camera angles."""
    expected_paths: list[str] = []
    for c in bible.characters:
        expected_paths += [cm.master_path(c.id), c.image, *(path for _, _, path in cm.all_parts(c.id))]
    char_count = len(expected_paths)
    for loc in bible.locations:
        expected_paths += [loc.scene_image, *(sa.angle_path(loc.id, angle) for angle in sa.ANGLES)]
    missing = [p for p in expected_paths if not (root / p).exists()]
    blank = [p for p in expected_paths if p not in missing and blank_problem(root / p)]
    char_missing = sum(1 for p in missing if p in expected_paths[:char_count])
    scene_expected = len(expected_paths) - char_count
    return AssetCoverage(
        character_images=char_count - char_missing,
        character_expected=char_count,
        scene_images=scene_expected - (len(missing) - char_missing),
        scene_expected=scene_expected,
        missing=missing,
        blank=blank,
    )
