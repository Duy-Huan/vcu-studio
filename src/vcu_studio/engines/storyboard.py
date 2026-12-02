"""Film-style storyboard: every shot opens on its own picture composed from the locked masters and a location angle.

Chaining one group frame through a whole episode let a single mistake spread (episode 2, 2026-11-30: a character turned
into a giant corgi for three clips). Here each shot starts from a fresh picture built with Qwen-Image-Edit (up to three
reference pictures: two characters and the place; a third character is added in a second pass). The director reviews
the contact sheet before any video is rendered; `take` asks for another version of one shot only.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw
from pydantic import BaseModel

from vcu_studio.core.models import WorldBible
from vcu_studio.core.script_models import CameraShot, EpisodeScript
from vcu_studio.engines.image_gen import CameraModels, appearance_of

KEYFRAME_SIZE = (768, 1344)
SHEET_CELL = (240, 420)
SHEET_COLUMNS = 6
FRAMINGS = {
    "wide": "Wide shot showing the characters full body inside the whole place",
    "two_shot": "Two-shot from the knees up, both characters large in frame",
    "medium": "Medium shot from the waist up",
    "close_up": "Close-up of the face and shoulders, the background softly out of focus",
    "over_shoulder": "Over-the-shoulder shot, the nearest character seen partly from behind in the foreground",
}
KEEP = "Keep every character's face, species, fur and clothes exactly as in their own picture."
LOOK = "Cinematic film still, 3D animated feature film, natural colours, depth of field, motivated lighting."


class StoryboardError(Exception):
    code = "STORYBOARD_INVALID"


class Storyboard(BaseModel):
    frames: list[Path]  # opening picture of every segment, in order
    sheet: Path


def is_storyboarded(script: EpisodeScript) -> bool:
    """Any shot on any line or beat switches the episode to film style (and then every one of them needs a shot)."""
    return any(line.shot or (line.beat and line.beat.shot) for _, line in script.ordered_lines())


def shots_for(segments: list[Any]) -> list[CameraShot]:
    missing = [s.index for s in segments if s.shot is None]
    if missing:
        raise StoryboardError(
            f"segments {missing} have no shot: every line and beat of a storyboarded episode needs one"
        )
    return [s.shot for s in segments]


def board_dir(work: Path) -> Path:
    """The same folder whether called for the storyboard review or from inside the render's tmp/i2v folder."""
    episode = work.parent.parent if work.name == "i2v" and work.parent.name == "tmp" else work
    return episode / "storyboard"


def validate_shot(shot: CameraShot, script: EpisodeScript, bible: WorldBible) -> str:
    """Return the location id of the shot after checking every name against the world bible."""
    known = {c.id for c in bible.characters}
    unknown = [c for c in shot.characters if c not in known]
    if unknown:
        raise StoryboardError(f"unknown characters in a shot: {unknown}")
    location = shot.location or script.location_id
    if location not in {loc.id for loc in bible.locations}:
        raise StoryboardError(f"unknown location in a shot: {location}")
    return location


def without_clothes(appearance: str) -> str:
    """The species and props of a description, minus its clothes (an outfit picture shows those instead)."""
    return re.sub(r",? wearing .*?(?=, holding |$)", "", appearance)


def keyframe_prompt(
    shot: CameraShot,
    characters: list[str],
    bible: WorldBible,
    picture_of_scene: int,
    dressed: set[str] | frozenset[str] = frozenset(),
) -> str:
    """`dressed`: characters whose picture is a wardrobe outfit, so the words must not describe other clothes."""
    by_id = {c.id: c for c in bible.characters}

    def who_is(n: int, cid: str, side: str) -> str:
        if cid in dressed:
            return (
                f"The character of Picture {n} ({without_clothes(appearance_of(by_id[cid]))}) is {side}, wearing "
                f"exactly the clothes shown in Picture {n}."
            )
        return f"The character of Picture {n} ({appearance_of(by_id[cid])}) is {side}."

    who = " ".join(
        who_is(n, cid, side)
        for n, (cid, side) in enumerate(zip(characters, _sides(len(characters)), strict=True), start=1)
    )
    return (
        f"{LOOK} {FRAMINGS[shot.framing]}, in the real place of Picture {picture_of_scene}: same trees, buildings, "
        f"props and light as Picture {picture_of_scene}. {who} Action: {shot.staging}. {KEEP} Only these characters, "
        "each appears exactly once, no other people or animals. No text, no captions, no new signs."
    )


def add_character_prompt(shot: CameraShot, character_id: str, bible: WorldBible, dressed: bool = False) -> str:
    newcomer = appearance_of(next(c for c in bible.characters if c.id == character_id))
    if dressed:
        newcomer = f"{without_clothes(newcomer)}, wearing exactly the clothes shown in Picture 2"
    return (
        f"Add the character of Picture 2 ({newcomer}) on the right side of Picture 1, naturally taking part in the "
        f"action: {shot.staging}. Keep the characters, place, framing and light of Picture 1 unchanged. {KEEP} Each "
        "character appears exactly once. No text."
    )


def _sides(count: int) -> list[str]:
    return ["in the middle of the frame"] if count == 1 else ["on the left", "on the right", "further right"][:count]


def keyframe_workflow(images: list[str], prompt: str, seed: int, models: CameraModels) -> dict[str, Any]:
    """Qwen-Image-Edit with up to three reference pictures (the 4-step setting verified on episode 2)."""

    def node(class_type: str, **inputs: Any) -> dict[str, Any]:
        return {"class_type": class_type, "inputs": inputs}

    refs = {f"image{n}": [str(20 + n), 0] for n in range(1, len(images) + 1)}

    def encode(text: str) -> dict[str, Any]:
        return node("TextEncodeQwenImageEditPlus", clip=["11", 0], vae=["12", 0], prompt=text, **refs)

    def method(conditioning: str) -> dict[str, Any]:
        return node(
            "FluxKontextMultiReferenceLatentMethod",
            conditioning=[conditioning, 0],
            reference_latents_method="index_timestep_zero",
        )

    graph = {str(20 + n): node("LoadImage", image=name) for n, name in enumerate(images, start=1)}
    graph.update(
        {
            "10": node("UNETLoader", unet_name=models.unet, weight_dtype="default"),
            "13": node("LoraLoaderModelOnly", model=["10", 0], lora_name=models.speed_lora, strength_model=1.0),
            "15": node("ModelSamplingAuraFlow", model=["13", 0], shift=3.1),
            "16": node("CFGNorm", model=["15", 0], strength=1.0),
            "11": node("CLIPLoader", clip_name=models.clip, type="qwen_image"),
            "12": node("VAELoader", vae_name=models.vae),
            "6": encode(prompt),
            "7": encode(""),
            "31": method("6"),
            "32": method("7"),
            "5": node("EmptySD3LatentImage", width=KEYFRAME_SIZE[0], height=KEYFRAME_SIZE[1], batch_size=1),
            "3": node(
                "KSampler",
                model=["16", 0],
                positive=["31", 0],
                negative=["32", 0],
                latent_image=["5", 0],
                seed=seed,
                steps=4,
                cfg=1.0,
                sampler_name="euler",
                scheduler="simple",
                denoise=1.0,
            ),
            "8": node("VAEDecode", samples=["3", 0], vae=["12", 0]),
            "9": node("SaveImage", filename_prefix="vcu_shot", images=["8", 0]),
        }
    )
    return graph


def contact_sheet(frames: list[Path], labels: list[str], out: Path) -> Path:
    width, height = SHEET_CELL
    rows = (len(frames) + SHEET_COLUMNS - 1) // SHEET_COLUMNS
    sheet = Image.new("RGB", (width * SHEET_COLUMNS, height * rows), "black")
    for n, (frame, label) in enumerate(zip(frames, labels, strict=True)):
        at = ((n % SHEET_COLUMNS) * width, (n // SHEET_COLUMNS) * height)
        with Image.open(frame) as img:
            sheet.paste(img.convert("RGB").resize(SHEET_CELL), at)
        ImageDraw.Draw(sheet).text((at[0] + 6, at[1] + 6), label, fill="yellow", stroke_width=2, stroke_fill="black")
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out
