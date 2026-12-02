"""Talking-sitcom video tier on ComfyUI: the whole cast shares one frame, talks and gestures with the voice-over.

1. Phantom-Wan turns the locked character masters (+ the scene) straight into one group clip.
2. Wan I2V + InfiniteTalk animates that group turn by turn: the audio drives lips, head, hands and body; a mask
   keeps the voice on the speaker's side of the frame. Each clip continues from the previous clip's last frame and
   every new act restarts from the clean group frame so identity cannot drift for a whole episode.
A failed clip is retried with a new seed; after `ATTEMPTS` the render stops. A still image is never substituted.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import sys
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from PIL import Image, ImageDraw, ImageOps, ImageStat
from pydantic import BaseModel, Field

from vcu_studio.core.duration_policy import DurationPolicy
from vcu_studio.core.models import WorldBible
from vcu_studio.core.runner import Runner
from vcu_studio.core.script_models import CameraShot, EpisodeScript
from vcu_studio.engines import clip_qc
from vcu_studio.engines import scene_angles as sa
from vcu_studio.engines import storyboard as sb
from vcu_studio.engines import wardrobe as wb_engine
from vcu_studio.engines.image_gen import SCENE_PROMPTS, CameraModels, appearance_of
from vcu_studio.engines.satire_craft import GESTURES
from vcu_studio.engines.shot_director import BASE_TAIL_SEC, Shot, ShotPlan
from vcu_studio.engines.tts_engine import TimelineEntry, TtsResult

FPS = 25  # InfiniteTalk's audio features are sampled at 25 fps
WIDTH, HEIGHT = 480, 832  # what Wan 14B can do on a 12 GB card; upscaled to 1080x1920 by the editor
CHUNK_FRAMES = 81
MOTION_FRAMES = 9  # frames carried into the next chunk
MAX_SEGMENT_SEC = 8.0
ESTABLISH_MIN_SEC = 0.4
MAX_REFERENCES = 4  # Phantom's limit
GROUP_FRAMES = 49
ATTEMPTS = 3
MIN_CLIP_BYTES = 50_000  # a real 480x832 clip is > 100 KB; smaller clips are blank/corrupt
BLANK_MEAN_MIN = 8.0
BLANK_STDDEV_MIN = 3.0
STAGE_DIR = "assets/stages"  # rendered cast stages, generated once and committed like other assets
SEED_STEP = 1000
STEPS = 6  # talking clips, with the lightx2v step-distilled LoRA
# The cast clip is rendered once per episode at full quality: identity depends on Phantom's dual guidance.
# Verified: all three identities kept. Lower values (20 steps, 5.0/3.5) lost a character and made one human.
# The result is a bit saturated: grade and reframe the stage picture instead of weakening the guidance.
CAST_STEPS = 30
CAST_TEXT_CFG = 7.5
CAST_IMAGE_CFG = 5.0
LISTENER_REACTIONS = (
    "raises an eyebrow in doubt",
    "nods slowly with a small smile",
    "holds back a laugh",
    "frowns and crosses their arms",
    "stares with wide surprised eyes",
    "rolls their eyes and sips tea",
)
NEGATIVE = "static frame, frozen characters, extra characters, duplicated character, morphing faces, text, subtitles"


class ComfyError(Exception):
    pass


class TalkVideoError(Exception):
    code = "I2V_FAILED"


class CastTooLarge(TalkVideoError):
    code = "CAST_TOO_LARGE"


class Segment(BaseModel):
    index: int
    start: float
    end: float
    speaker: str | None
    layer: str
    emotion: str = "normal"
    action: str | None = None
    beat: bool = False  # non-verbal action shot
    reactions: dict[str, str] = Field(default_factory=dict)  # authored listener reactions
    angle: str | None = None  # camera set-up other than the main one
    shot: CameraShot | None = None  # film-style storyboard shot


class SegmentPlan(BaseModel):
    segments: list[Segment]
    total_sec: float
    extended_sec: float


def plan_segments(script: EpisodeScript, timeline: list[TimelineEntry], policy: DurationPolicy) -> SegmentPlan:
    """Contiguous turns covering the whole video, pauses and tail included, so every second moves."""
    lines = script.ordered_lines()
    turns: list[Segment] = []

    def add(
        start: float,
        end: float,
        speaker: str | None,
        layer: str,
        emotion: str,
        action: str | None,
        beat: bool = False,
        angle: str | None = None,
        reactions: dict[str, str] | None = None,
        shot: CameraShot | None = None,
    ) -> None:
        pieces = max(1, math.ceil((end - start) / MAX_SEGMENT_SEC - 1e-9))
        step = (end - start) / pieces
        for n in range(pieces):
            turns.append(
                Segment(
                    index=len(turns),
                    start=start + n * step,
                    end=end if n == pieces - 1 else start + (n + 1) * step,
                    speaker=speaker,
                    layer=layer,
                    emotion=emotion,
                    action=action,
                    beat=beat,
                    angle=angle,
                    reactions=reactions or {},
                    shot=shot,
                )
            )

    cursor = 0.0
    if timeline[0].start >= ESTABLISH_MIN_SEC:
        cursor = timeline[0].start
        add(0.0, cursor, None, timeline[0].layer, "normal", None, shot=lines[timeline[0].index][1].shot)
    for i, entry in enumerate(timeline):
        line = lines[entry.index][1]
        end = timeline[i + 1].start if i + 1 < len(timeline) else entry.end + line.pause_after_sec + line.beat_seconds()
        spoken_until = end - line.beat_seconds()
        add(
            cursor,
            spoken_until,
            entry.character_id,
            entry.layer,
            line.emotion,
            line.action,
            angle=line.angle,
            reactions=line.reactions,
            shot=line.shot,
        )
        if line.beat:
            beat = line.beat
            add(spoken_until, end, None, entry.layer, line.emotion, beat.description, True, beat.angle, shot=beat.shot)
        cursor = end
    extension = policy.extension_needed(cursor + BASE_TAIL_SEC)
    total = cursor + BASE_TAIL_SEC + extension
    policy.check(total)
    add(cursor, total, None, timeline[-1].layer, "happy", None, shot=turns[-1].shot)  # stay on the last picture
    return SegmentPlan(segments=turns, total_sec=total, extended_sec=extension)


def _wan_length(frames: int) -> int:
    return math.ceil((max(frames, MOTION_FRAMES + 4) - 1) / 4) * 4 + 1


def chunk_lengths(frames: int) -> list[int]:
    """Split a turn into Wan-valid (4n+1) chunks; every chunk after the first repeats `MOTION_FRAMES`."""
    chunks = [min(CHUNK_FRAMES, _wan_length(frames))]
    done = chunks[0]
    while done < frames:
        chunks.append(min(CHUNK_FRAMES, _wan_length(frames - done + MOTION_FRAMES)))
        done += chunks[-1] - MOTION_FRAMES
    return chunks


def master_path(character_id: str) -> str:
    return f"assets/characters/{character_id}/model/master.png"


def approved_stage_path(location_id: str, cast: list[str], angle: str | None) -> str:
    """Where a director-approved stage picture lives: used as is, never re-rendered."""
    suffix = f"@{angle}" if angle else ""
    return f"{STAGE_DIR}/{location_id}/{'-'.join(cast)}{suffix}.png"


def _episode_from_path(work: Path) -> int | None:
    for part in work.parts:
        m = re.fullmatch(r"ep_(\d+)", part)
        if m:
            return int(m.group(1))
    return None


def cast_references(
    script: EpisodeScript,
    bible: WorldBible,
    angle: str | None = None,
    *,
    root: Path | None = None,
    episode: int | None = None,
    wardrobe_script: EpisodeScript | None = None,
) -> list[str]:
    """`wardrobe_script`: the whole episode, so a character wears one outfit in every shot, whatever the shot's place."""
    cast = script.characters
    if len(cast) > MAX_REFERENCES:
        raise CastTooLarge(f"{len(cast)} characters, the video model takes at most {MAX_REFERENCES} references")
    manifest = wb_engine.load_manifest(root) if root is not None else None
    outfits = wb_engine.rendered_outfits(root, cast) if root is not None else {}
    plan = (
        wb_engine.resolve_wardrobe_plan(wardrobe_script or script, episode, manifest, set(outfits))
        if root is not None and episode is not None
        else None
    )
    refs: list[str] = []
    for cid in cast:
        oid = plan.assignments.get(cid) if plan is not None else None
        if oid in outfits:
            refs.append(outfits[oid])
        elif root is not None and oid is not None and wb_engine.resolve_overlay_file(root, oid, manifest).exists():
            cached = wb_engine.compose_character_overlay(root, cid, oid)
            refs.append(str(cached.relative_to(root)))
        else:
            refs.append(master_path(cid))
    if len(refs) < MAX_REFERENCES:
        location = next(loc for loc in bible.locations if loc.id == script.location_id)
        refs.append(sa.angle_path(location.id, angle) if angle else location.scene_image)
    return refs


def _seats(count: int) -> list[str]:
    names = {
        1: ["In the middle"],
        2: ["On the left", "On the right"],
        3: ["On the left", "In the middle", "On the right"],
    }
    return names.get(count, ["On the far left", "Second from the left", "Third from the left", "On the far right"])


def _cast_text(script: EpisodeScript, bible: WorldBible) -> str:
    """English, one sentence per seat: the speaker masks assume this left-to-right order."""
    by_id = {c.id: c for c in bible.characters}
    seats = _seats(len(script.characters))
    return " ".join(
        f"{seat} is an {appearance_of(by_id[cid])}." for seat, cid in zip(seats, script.characters, strict=True)
    )


def cast_prompt(script: EpisodeScript, bible: WorldBible, angle: str | None = None) -> str:
    camera = f"Camera: {sa.ANGLES[angle]}. " if angle else ""
    location = next(loc for loc in bible.locations if loc.id == script.location_id)
    return (
        f"A Vietnamese countryside sitcom, one eye-level shot of {len(script.characters)} anthropomorphic animal "
        f"villagers. {_cast_text(script, bible)} Each one keeps exactly their own face, fur and clothes from the "
        "reference pictures. They are arranged in a natural staggered semi-circle with foreground and midground depth "
        "around the scene—some seated, some standing or leaning casually toward props and each other with varied "
        "three-quarter angles and expressive postures, never lined up stiffly in a flat horizontal row. Close medium "
        "group shot: together they fill the frame, seen from the knees up, faces large and clear, natural soft "
        "colours, gentle overcast daylight. "
        f"{camera}The place: {SCENE_PROMPTS.get(location.id, location.name)} Static camera."
    )


def stage_angle_prompt(script: EpisodeScript, bible: WorldBible, angle: str) -> str:
    """3D camera re-projection prompt: keep the exact cast & spatial layout from image1 inside image2's angle."""
    location = next(loc for loc in bible.locations if loc.id == script.location_id)
    return (
        f"{sa.POSES[angle]}. Re-photograph the exact 3D scene and characters from image1 from this new camera "
        f"angle, anchored naturally inside the matching location view in image2 ({sa.ANGLES[angle]}). "
        f"{_cast_text(script, bible)} Keep every character's exact face, fur, clothing, props, and 3D relative "
        f"positions from image1 consistent in space; natural overcast daylight matching "
        f"{SCENE_PROMPTS.get(location.id, location.name)}."
    )


def listener_reactions(segment: Segment, count: int) -> list[str]:
    """A different face for each listener, rotating from turn to turn."""
    return [LISTENER_REACTIONS[(segment.index + n) % len(LISTENER_REACTIONS)] for n in range(count)]


def talk_prompt(segment: Segment, script: EpisodeScript, bible: WorldBible) -> str:
    base = f"Vietnamese countryside sitcom, the whole group stays in frame. {_cast_text(script, bible)} Static camera."
    if segment.beat:
        return f"{base} An action moment, nobody speaks, mouths closed: {segment.action}. Big, clear body movement."
    if segment.speaker is None:
        return f"{base} For this moment nobody speaks: they sip tea, glance at each other, nod and laugh quietly."
    by_id = {c.id: c for c in bible.characters}
    speaker = appearance_of(by_id[segment.speaker])
    action = segment.action or GESTURES.get(segment.emotion, GESTURES["normal"])
    listeners = [c for c in script.characters if c != segment.speaker]
    reactions = " ".join(
        f"The {appearance_of(by_id[cid])} listens with mouth closed and {segment.reactions.get(cid, reaction)}."
        for cid, reaction in zip(listeners, listener_reactions(segment, len(listeners)), strict=True)
    )
    return (
        f"{base} Dynamic sitcom acting: characters can stand up, lean in, shift posture or move naturally for comedic "
        f"timing. Only the {speaker} is talking, with clear mouth movements, {action}, hand gestures and body "
        f"language following the voice. {reactions}"
    )


def cinematic_prompt(segment: Segment, shot: CameraShot, bible: WorldBible) -> str:
    """Video prompt of one storyboard shot: the picture is already composed, so only the performance is described."""
    by_id = {c.id: c for c in bible.characters}
    base = (
        f"Cinematic 3D animated feature film. {sb.FRAMINGS[shot.framing]}. {shot.staging}. Subtle cinematic camera, "
        "natural weight and body language, the characters keep their exact look."
    )
    if segment.beat:
        return f"{base} Nobody speaks, mouths closed. Action: {segment.action}."
    others = [c for c in shot.characters if c != segment.speaker]
    reactions = " ".join(
        f"The {appearance_of(by_id[cid])} keeps their mouth closed and {segment.reactions.get(cid, reaction)}."
        for cid, reaction in zip(others, listener_reactions(segment, len(others)), strict=True)
    )
    if segment.speaker not in shot.characters:
        return f"{base} A voice is heard off screen; nobody in frame speaks. {reactions}"
    action = segment.action or GESTURES.get(segment.emotion, GESTURES["normal"])
    return (
        f"{base} Only the {appearance_of(by_id[segment.speaker])} is talking, with clear mouth movements, {action}. "
        f"{reactions}"
    )


def speaker_box(cast: list[str], speaker: str | None) -> tuple[float, float]:
    """Horizontal slice of the frame where a character sits (the group is staged in cast order)."""
    if speaker is None or speaker not in cast:
        return (0.0, 1.0)
    n = cast.index(speaker)
    return (n / len(cast), (n + 1) / len(cast))


def write_masks(work: Path, cast: list[str], speaker: str | None) -> tuple[Path, Path]:
    x0, x1 = speaker_box(cast, speaker)
    work.mkdir(parents=True, exist_ok=True)
    name = speaker or "none"
    speaking = Image.new("L", (WIDTH, HEIGHT), 0)
    ImageDraw.Draw(speaking).rectangle((round(x0 * WIDTH), 0, round(x1 * WIDTH) - 1, HEIGHT), fill=255)
    paths = (work / f"mask_{name}.png", work / f"mask_{name}_others.png")
    speaking.save(paths[0])
    speaking.point(lambda v: 255 - v).save(paths[1])
    return paths


# ------------------------------------------------------------------ ComfyUI graphs
class CastModels(BaseModel):
    unet: str = "Phantom-Wan-14B_fp8_e4m3fn.safetensors"
    clip: str = "umt5_xxl_fp8_e4m3fn_scaled.safetensors"
    vae: str = "wan_2.1_vae.safetensors"


class TalkModels(BaseModel):
    unet: str = "wan2.1_i2v_480p_14B_fp8_scaled.safetensors"
    lora: str = "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors"
    patch: str = "wan2.1_infiniteTalk_multi_fp16.safetensors"
    clip: str = "umt5_xxl_fp8_e4m3fn_scaled.safetensors"
    clip_vision: str = "clip_vision_h.safetensors"
    audio_encoder: str = "wav2vec2-chinese-base_fp16.safetensors"
    vae: str = "wan_2.1_vae.safetensors"


class TalkInputs(BaseModel):
    start_image: str
    audio: str
    silence: str | None = None  # silence + both masks: only when someone else shares the frame
    mask: str | None = None
    other_mask: str | None = None
    prompt: str
    frames: int
    seed: int


class _Graph:
    def __init__(self) -> None:
        self.nodes: dict[str, Any] = {}

    def add(self, class_type: str, **inputs: Any) -> list[Any]:
        key = str(len(self.nodes) + 1)
        self.nodes[key] = {"class_type": class_type, "inputs": inputs}
        return [key, 0]


def _out(link: list[Any], slot: int) -> list[Any]:
    return [link[0], slot]


def _base(g: _Graph, unet: str, lora: str, clip: str, vae: str, prompt: str) -> tuple[list[Any], ...]:
    model = g.add("UNETLoader", unet_name=unet, weight_dtype="default")
    model = g.add("LoraLoaderModelOnly", model=model, lora_name=lora, strength_model=1.0)
    model = g.add("ModelSamplingSD3", model=model, shift=8.0)
    text = g.add("CLIPLoader", clip_name=clip, type="wan")
    positive = g.add("CLIPTextEncode", clip=text, text=prompt)
    negative = g.add("CLIPTextEncode", clip=text, text=NEGATIVE)
    return model, positive, negative, g.add("VAELoader", vae_name=vae)


def _sample(
    g: _Graph, model: list[Any], positive: list[Any], negative: list[Any], latent: list[Any], seed: int
) -> list[Any]:
    return g.add(
        "KSampler",
        model=model,
        positive=positive,
        negative=negative,
        latent_image=latent,
        seed=seed,
        steps=STEPS,
        cfg=1.0,
        sampler_name="uni_pc",
        scheduler="simple",
        denoise=1.0,
    )


def _save(g: _Graph, images: list[Any], fps: int) -> None:
    video = g.add("CreateVideo", images=images, fps=fps)
    g.add("SaveVideo", video=video, filename_prefix="vcu_video", **{"format": "auto", "format.codec": "auto"})


def cast_workflow(references: list[str], prompt: str, seed: int, models: CastModels) -> dict[str, Any]:
    g = _Graph()
    model = g.add("UNETLoader", unet_name=models.unet, weight_dtype="default")
    model = g.add("ModelSamplingSD3", model=model, shift=5.0)
    text = g.add("CLIPLoader", clip_name=models.clip, type="wan")
    positive = g.add("CLIPTextEncode", clip=text, text=prompt)
    negative = g.add("CLIPTextEncode", clip=text, text=NEGATIVE)
    vae = g.add("VAELoader", vae_name=models.vae)
    images = g.add("LoadImage", image=references[0])
    for ref in references[1:]:
        images = g.add("ImageBatch", image1=images, image2=g.add("LoadImage", image=ref))
    cond = g.add(
        "WanPhantomSubjectToVideo",
        positive=positive,
        negative=negative,
        vae=vae,
        images=images,
        width=WIDTH,
        height=HEIGHT,
        length=GROUP_FRAMES,
        batch_size=1,
    )
    guider = g.add(
        "DualCFGGuider",
        model=model,
        cond1=cond,
        cond2=_out(cond, 1),
        negative=_out(cond, 2),
        cfg_conds=CAST_TEXT_CFG,
        cfg_cond2_negative=CAST_IMAGE_CFG,
        style="regular",
    )
    sampled = g.add(
        "SamplerCustomAdvanced",
        noise=g.add("RandomNoise", noise_seed=seed),
        guider=guider,
        sampler=g.add("KSamplerSelect", sampler_name="uni_pc"),
        sigmas=g.add("BasicScheduler", model=model, scheduler="simple", steps=CAST_STEPS, denoise=1.0),
        latent_image=_out(cond, 3),
    )
    _save(g, g.add("VAEDecode", samples=sampled, vae=vae), 24)
    return g.nodes


def talk_workflow(inputs: TalkInputs, models: TalkModels) -> dict[str, Any]:
    g = _Graph()
    model, positive, negative, vae = _base(g, models.unet, models.lora, models.clip, models.vae, inputs.prompt)
    patch = g.add("ModelPatchLoader", name=models.patch)
    start = g.add("LoadImage", image=inputs.start_image)
    vision = g.add(
        "CLIPVisionEncode",
        clip_vision=g.add("CLIPVisionLoader", clip_name=models.clip_vision),
        image=start,
        crop="center",
    )
    encoder = g.add("AudioEncoderLoader", audio_encoder_name=models.audio_encoder)

    def encode(name: str) -> list[Any]:
        return g.add("AudioEncoderEncode", audio_encoder=encoder, audio=g.add("LoadAudio", audio=name))

    voice = encode(inputs.audio)
    speakers: dict[str, Any] = {"mode": "single_speaker"}
    if inputs.other_mask is not None:  # an all-black "others" mask renders a black clip, so solo shots send none
        quiet = encode(str(inputs.silence))
        mask, others = (g.add("LoadImageMask", image=name, channel="red") for name in (inputs.mask, inputs.other_mask))
        speakers = {"mode": "two_speakers", "mode.audio_encoder_output_2": quiet, "mode.mask_1": mask}
        speakers["mode.mask_2"] = others
    video: list[Any] | None = None
    for n, length in enumerate(chunk_lengths(inputs.frames)):
        extra = {} if video is None else {"previous_frames": video}
        talk = g.add(
            "WanInfiniteTalkToVideo",
            **speakers,
            model=model,
            model_patch=patch,
            positive=positive,
            negative=negative,
            vae=vae,
            width=WIDTH,
            height=HEIGHT,
            length=length,
            clip_vision_output=vision,
            start_image=start,
            audio_encoder_output_1=voice,
            motion_frame_count=MOTION_FRAMES,
            audio_scale=1.0,
            **extra,
        )
        sampled = _sample(g, talk, _out(talk, 1), _out(talk, 2), _out(talk, 3), inputs.seed + n)
        frames = g.add("VAEDecode", samples=sampled, vae=vae)
        if video is None:
            video = frames
        else:
            fresh = g.add("ImageFromBatch", image=frames, batch_index=MOTION_FRAMES, length=length - MOTION_FRAMES)
            video = g.add("ImageBatch", image1=video, image2=fresh)
    assert video is not None  # chunk_lengths always returns at least one chunk
    _save(g, video, FPS)
    return g.nodes


def silent_workflow(start_image: str, prompt: str, frames: int, seed: int, models: TalkModels) -> dict[str, Any]:
    """Pure Wan 2.1 I2V for non-speaking shots (action beats, tail): avoids InfiniteTalk empty-mask black frames."""
    g = _Graph()
    model, positive, negative, vae = _base(g, models.unet, models.lora, models.clip, models.vae, prompt)
    start = g.add("LoadImage", image=start_image)
    vision = g.add(
        "CLIPVisionEncode",
        clip_vision=g.add("CLIPVisionLoader", clip_name=models.clip_vision),
        image=start,
        crop="center",
    )
    length = max(5, math.ceil((frames - 1) / 4) * 4 + 1)
    cond = g.add(
        "WanImageToVideo",
        positive=positive,
        negative=negative,
        vae=vae,
        width=WIDTH,
        height=HEIGHT,
        length=length,
        batch_size=1,
        clip_vision_output=vision,
        start_image=start,
    )
    sampled = _sample(g, model, cond, _out(cond, 1), _out(cond, 2), seed)
    _save(g, g.add("VAEDecode", samples=sampled, vae=vae), FPS)
    return g.nodes


def stage_angle_workflow(
    stage_name: str, scene_angle_name: str, prompt: str, seed: int, models: CameraModels
) -> dict[str, Any]:
    """3D multi-angle stage projection: Qwen-Image-Edit 2511 + multiple-angles LoRA with master stage + scene angle."""
    g = _Graph()
    unet = g.add("UNETLoader", unet_name=models.unet, weight_dtype="default")
    fast = g.add("LoraLoaderModelOnly", model=unet, lora_name=models.speed_lora, strength_model=1.0)
    angled = g.add("LoraLoaderModelOnly", model=fast, lora_name=models.angle_lora, strength_model=0.9)
    aura = g.add("ModelSamplingAuraFlow", model=angled, shift=3.1)
    model = g.add("CFGNorm", model=aura, strength=1.0)
    clip = g.add("CLIPLoader", clip_name=models.clip, type="qwen_image")
    vae = g.add("VAELoader", vae_name=models.vae)
    img1 = g.add("FluxKontextImageScale", image=g.add("LoadImage", image=stage_name))
    img2 = g.add("FluxKontextImageScale", image=g.add("LoadImage", image=scene_angle_name))
    pos_raw = g.add("TextEncodeQwenImageEditPlus", clip=clip, vae=vae, image1=img1, image2=img2, prompt=prompt)
    neg_raw = g.add("TextEncodeQwenImageEditPlus", clip=clip, vae=vae, image1=img1, image2=img2, prompt="")
    pos = g.add(
        "FluxKontextMultiReferenceLatentMethod", conditioning=pos_raw, reference_latents_method="index_timestep_zero"
    )
    neg = g.add(
        "FluxKontextMultiReferenceLatentMethod", conditioning=neg_raw, reference_latents_method="index_timestep_zero"
    )
    latent = g.add("EmptySD3LatentImage", width=WIDTH, height=HEIGHT, batch_size=1)
    sampled = g.add(
        "KSampler",
        model=model,
        positive=pos,
        negative=neg,
        latent_image=latent,
        seed=seed,
        steps=4,
        cfg=1.0,
        sampler_name="euler",
        scheduler="simple",
        denoise=1.0,
    )
    decoded = g.add("VAEDecode", samples=sampled, vae=vae)
    g.add("SaveImage", filename_prefix="vcu_stage", images=decoded)
    return g.nodes


def verify_segment_clip(clip: Path, frame: Path, min_bytes: int = MIN_CLIP_BYTES) -> str | None:
    """Reject tiny or blank/solid-color clips before they ever enter the final edit."""
    size = clip.stat().st_size
    if size < min_bytes:
        return f"clip too small ({size} bytes < {min_bytes})"
    with Image.open(frame) as img:
        stat = ImageStat.Stat(img.convert("L"))
    mean, std = stat.mean[0], stat.stddev[0]
    if mean < BLANK_MEAN_MIN or std < BLANK_STDDEV_MIN:
        return f"blank frame (mean={mean:.1f}, std={std:.1f})"
    return None


def _report_failure(clip: Path, attempt: int, problem: str) -> None:
    """Say so the moment a take is thrown away: a silent retry costs another 20 GPU minutes unnoticed."""
    event = {"at": datetime.now().isoformat(timespec="seconds"), "clip": clip.stem, "attempt": attempt}
    with (clip.parent / "render_status.jsonl").open("a", encoding="utf-8") as log:
        log.write(json.dumps({**event, "problem": problem}, ensure_ascii=False) + "\n")
    print(f"RENDER rejected {clip.stem} attempt {attempt}: {problem}", file=sys.stderr, flush=True)


# ------------------------------------------------------------------ ComfyUI client
class VideoHttp(Protocol):
    def post_json(self, url: str, payload: dict[str, Any]) -> dict[str, Any]: ...
    def get_json(self, url: str) -> dict[str, Any]: ...
    def get_bytes(self, url: str, params: dict[str, str]) -> bytes: ...
    def post_file(self, url: str, filename: str, data: bytes) -> dict[str, Any]: ...
    def post_empty(self, url: str, payload: dict[str, Any]) -> None: ...


class VideoClient(Protocol):
    def upload(self, path: Path, name: str) -> str: ...
    def run(self, workflow: dict[str, Any]) -> bytes: ...
    def free(self) -> None: ...


class ComfyVideoClient:
    def __init__(
        self,
        url: str,
        http: VideoHttp,
        sleep: Callable[[float], None] = time.sleep,
        max_polls: int = 3600,  # 3 h at 3 s: a long turn on a 12 GB card is slow, not stuck
        poll_interval: float = 3.0,
        before_run: Callable[[], object] | None = None,  # e.g. a memory guard that restarts a bloated server
    ) -> None:
        self.url, self.http, self.sleep = url.rstrip("/"), http, sleep
        self.max_polls, self.poll_interval, self.before_run = max_polls, poll_interval, before_run

    def upload(self, path: Path, name: str) -> str:
        up = self.http.post_file(f"{self.url}/upload/image", name, path.read_bytes())
        return f"{up['subfolder']}/{up['name']}" if up.get("subfolder") else str(up["name"])

    def run(self, workflow: dict[str, Any]) -> bytes:
        if self.before_run:
            self.before_run()
        prompt_id = self.http.post_json(f"{self.url}/prompt", {"prompt": workflow}).get("prompt_id")
        if not prompt_id:
            raise ComfyError("ComfyUI returned no prompt_id")
        for _ in range(self.max_polls):
            history = self.http.get_json(f"{self.url}/history/{prompt_id}")
            if prompt_id in history:
                break
            self.sleep(self.poll_interval)
        else:
            raise ComfyError(f"timeout waiting for ComfyUI prompt {prompt_id}")
        entry = history[prompt_id]
        status = entry.get("status", {})
        if status.get("status_str") == "error":
            raise ComfyError(f"ComfyUI failed: {str(status.get('messages'))[-500:]}")
        outputs = [f for node in entry["outputs"].values() for group in node.values() for f in group]
        files = [f for f in outputs if _is_video(f)] or [f for f in outputs if _is_image(f)]
        if not files:
            raise ComfyError("ComfyUI produced no video")
        return self.http.get_bytes(f"{self.url}/view", {k: str(files[0][k]) for k in ("filename", "subfolder", "type")})

    def free(self) -> None:
        """Hand the GPU back before Whisper / NVENC run."""
        self.http.post_empty(f"{self.url}/free", {"unload_models": True, "free_memory": True})


def _is_video(item: Any) -> bool:
    return isinstance(item, dict) and str(item.get("filename", "")).endswith((".mp4", ".webm", ".mov"))


def _is_image(item: Any) -> bool:
    return isinstance(item, dict) and str(item.get("filename", "")).endswith((".png", ".jpg", ".jpeg", ".webp"))


# ------------------------------------------------------------------ engine
def _same_take(before: Segment, now: Segment) -> bool:
    return before.speaker == now.speaker and before.shot == now.shot and not before.beat


def _edit_shot(segment: Segment, start: Path, clip: Path) -> Shot:
    return Shot(
        index=segment.index,
        start=segment.start,
        end=segment.end,
        shot_type="ensemble",
        image=str(start),
        focus=(0.5, 0.5),
        zoom_from=1.0,
        zoom_to=1.0,
        speaker=segment.speaker,
        layer=segment.layer,
        lip_clip=str(clip),
    )


def _digest(*parts: bytes | str) -> str:
    h = hashlib.sha256()
    for part in parts:
        h.update(part.encode() if isinstance(part, str) else part)
    return h.hexdigest()[:12]


class TalkVideoEngine:
    def __init__(
        self,
        root: Path,
        client: VideoClient,
        runner: Runner,
        cast_models: CastModels | None = None,
        talk_models: TalkModels | None = None,
        camera_models: CameraModels | None = None,
    ) -> None:
        self.root, self.client, self.runner = root, client, runner
        self.cast_models = cast_models or CastModels()
        self.talk_models = talk_models or TalkModels()
        self.camera_models = camera_models or CameraModels()

    def render(
        self, script: EpisodeScript, tts: TtsResult, bible: WorldBible, policy: DurationPolicy, work: Path
    ) -> ShotPlan:
        """Render every turn to a clip; finished clips are reused, so an interrupted render resumes."""
        plan = plan_segments(script, tts.timeline, policy)
        if sb.is_storyboarded(script):
            return self._render_storyboard(script, tts, bible, plan, work)
        angles = sorted({s.angle for s in plan.segments if s.angle})
        ep = _episode_from_path(work)
        master_refs = [self.root / rel for rel in cast_references(script, bible, None, root=self.root, episode=ep)]
        angle_scenes = {a: self.root / sa.angle_path(script.location_id, a) for a in angles}
        for ref in [*master_refs, *angle_scenes.values()]:
            if not ref.exists():
                raise TalkVideoError(f"missing asset: {ref.relative_to(self.root)}")
        work.mkdir(parents=True, exist_ok=True)
        try:
            return self._render(script, tts, bible, plan, master_refs, angle_scenes, work)
        finally:
            self.client.free()

    def _render(
        self,
        script: EpisodeScript,
        tts: TtsResult,
        bible: WorldBible,
        plan: SegmentPlan,
        master_refs: list[Path],
        angle_scenes: dict[str, Path],
        work: Path,
    ) -> ShotPlan:
        master_stage = self._group_frame(script, bible, master_refs, work, None)
        stages: dict[str | None, Path] = {None: master_stage}
        for angle, scene_angle in angle_scenes.items():
            stages[angle] = self._angle_stage(script, bible, master_stage, scene_angle, angle)
        silence = self._silence(work)
        shots: list[Shot] = []
        last: dict[str | None, Path] = {}  # continuity per camera
        layer = ""
        for segment in plan.segments:
            if segment.layer != layer:
                layer = segment.layer
                last.clear()  # a new act restarts from the clean stage
            start = last.get(segment.angle, stages[segment.angle])
            clip = self._segment_clip(script, tts, bible, segment, start, silence, work)
            frame = work / f"seg_{segment.index:03d}_last.png"
            self.runner.run(["ffmpeg", "-y", "-sseof", "-0.2", "-i", str(clip), "-update", "1", str(frame)])
            last[segment.angle] = frame
            shots.append(_edit_shot(segment, start, clip))
        return ShotPlan(shots=shots, total_sec=plan.total_sec, extended_sec=plan.extended_sec)

    # ---------------------------------------------------------------- film-style storyboard
    def storyboard(
        self, script: EpisodeScript, tts: TtsResult, bible: WorldBible, policy: DurationPolicy, work: Path
    ) -> sb.Storyboard:
        """Compose the opening picture of every shot (cheap) so the director can approve them before the video."""
        segments = plan_segments(script, tts.timeline, policy).segments
        try:
            frames = self._keyframes(script, bible, sb.shots_for(segments), work)
        finally:
            self.client.free()
        labels = [
            f"{s.index:02d} {s.speaker or ('action' if s.beat else '-')} {s.shot.framing if s.shot else ''}"
            for s in segments
        ]
        sheet = sb.contact_sheet(frames, labels, sb.board_dir(work) / "storyboard.png")
        return sb.Storyboard(frames=frames, sheet=sheet)

    def _shot_references(self, script: EpisodeScript, bible: WorldBible, shot: CameraShot, work: Path) -> list[Path]:
        location = sb.validate_shot(shot, script, bible)
        framed = script.model_copy(update={"characters": shot.characters, "location_id": location})
        episode = _episode_from_path(work)
        refs = [
            self.root / r
            for r in cast_references(framed, bible, shot.angle, root=self.root, episode=episode, wardrobe_script=script)
        ]
        for ref in refs:
            if not ref.exists():
                raise TalkVideoError(f"missing asset: {ref.relative_to(self.root)}")
        return refs

    def _keyframes(self, script: EpisodeScript, bible: WorldBible, shots: list[CameraShot], work: Path) -> list[Path]:
        references = [self._shot_references(script, bible, shot, work) for shot in shots]  # all art, before the GPU
        folder = sb.board_dir(work)
        folder.mkdir(parents=True, exist_ok=True)
        return [self._keyframe(bible, shot, refs, folder) for shot, refs in zip(shots, references, strict=True)]

    def _keyframe(self, bible: WorldBible, shot: CameraShot, refs: list[Path], folder: Path) -> Path:
        *characters, scene = refs
        first = shot.characters[:2]
        pictures = [*characters[:2], scene]
        dressed = {cid for cid, ref in zip(shot.characters, characters, strict=True) if "outfits" in ref.parts}
        prompt = sb.keyframe_prompt(shot, first, bible, len(pictures), dressed)
        picture = self._picture(folder, pictures, prompt, shot.take)
        for cid, ref in zip(shot.characters[2:], characters[2:], strict=True):
            prompt = sb.add_character_prompt(shot, cid, bible, cid in dressed)
            picture = self._picture(folder, [picture, ref], prompt, shot.take)
        return picture

    def _picture(self, folder: Path, pictures: list[Path], prompt: str, take: int) -> Path:
        key = _digest(prompt, str(take), *(p.read_bytes() for p in pictures))
        out = folder / f"kf_{key}.png"
        if not out.exists():
            names = [self.client.upload(p, f"{key}_{i}_{p.name}") for i, p in enumerate(pictures)]
            self._generate(
                out, int(key[:8], 16), lambda seed: sb.keyframe_workflow(names, prompt, seed, self.camera_models)
            )
        return out

    def _render_storyboard(
        self, script: EpisodeScript, tts: TtsResult, bible: WorldBible, plan: SegmentPlan, work: Path
    ) -> ShotPlan:
        shots = sb.shots_for(plan.segments)
        work.mkdir(parents=True, exist_ok=True)
        try:
            frames = self._keyframes(script, bible, shots, work)
            silence = self._silence(work)
            clips: list[Shot] = []
            previous: tuple[Segment, Path] | None = None
            for segment, shot, frame in zip(plan.segments, shots, frames, strict=True):
                if previous and not segment.beat and _same_take(previous[0], segment):
                    start = previous[1]  # a long line split in pieces: carry on from where the last piece ended
                else:
                    start = self._fit_start(frame, work)
                speaking = segment.speaker if segment.speaker in shot.characters else None
                clip = self._segment_clip(
                    script.model_copy(update={"characters": shot.characters}),
                    tts,
                    bible,
                    segment.model_copy(update={"speaker": speaking}),
                    start,
                    silence,
                    work,
                    prompt=cinematic_prompt(segment, shot, bible),
                )
                last = work / f"seg_{segment.index:03d}_last.png"
                self.runner.run(["ffmpeg", "-y", "-sseof", "-0.2", "-i", str(clip), "-update", "1", str(last)])
                previous = (segment, last)
                clips.append(_edit_shot(segment, start, clip))
        finally:
            self.client.free()
        return ShotPlan(shots=clips, total_sec=plan.total_sec, extended_sec=plan.extended_sec)

    def _fit_start(self, frame: Path, work: Path) -> Path:
        """The video model works at 480x832: crop the storyboard picture to that shape."""
        out = work / f"start_{frame.stem}.png"
        if not out.exists():
            with Image.open(frame) as img:
                ImageOps.fit(img.convert("RGB"), (WIDTH, HEIGHT)).save(out)
        return out

    def _silence(self, work: Path) -> Path:
        silence = work / "silence.wav"
        self.runner.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "0.500", str(silence)])
        return silence

    def _group_frame(
        self, script: EpisodeScript, bible: WorldBible, references: list[Path], work: Path, angle: str | None
    ) -> Path:
        approved = self.root / approved_stage_path(script.location_id, script.characters, angle)
        if approved.exists():
            return approved
        prompt = cast_prompt(script, bible, angle)
        key = _digest(prompt, *(r.read_bytes() for r in references))
        # A shared asset: any later episode with the same cast, place and camera reuses it.
        clip = self.root / STAGE_DIR / script.location_id / f"group_{key}.mp4"
        if not clip.exists():
            clip.parent.mkdir(parents=True, exist_ok=True)
            names = [self.client.upload(ref, f"{key}_{i}_{ref.name}") for i, ref in enumerate(references)]
            self._generate(clip, int(key[:8], 16), lambda s: cast_workflow(names, prompt, s, self.cast_models))
        frame = work / f"group_{key}_group.png"
        self.runner.run(["ffmpeg", "-y", "-i", str(clip), "-frames:v", "1", "-update", "1", str(frame)])
        return frame

    def _angle_stage(
        self, script: EpisodeScript, bible: WorldBible, master_stage: Path, scene_angle: Path, angle: str
    ) -> Path:
        approved = self.root / approved_stage_path(script.location_id, script.characters, angle)
        if approved.exists():
            return approved
        prompt = stage_angle_prompt(script, bible, angle)
        key = _digest("stage_3d", angle, prompt, master_stage.read_bytes(), scene_angle.read_bytes())
        stage_png = self.root / STAGE_DIR / script.location_id / f"stage_{key}@{angle}.png"
        if not stage_png.exists():
            stage_png.parent.mkdir(parents=True, exist_ok=True)
            stage_name = self.client.upload(master_stage, f"{key}_master_{master_stage.name}")
            scene_name = self.client.upload(scene_angle, f"{key}_scene_{scene_angle.name}")
            self._generate(
                stage_png,
                int(key[:8], 16),
                lambda s: stage_angle_workflow(stage_name, scene_name, prompt, s, self.camera_models),
            )
        return stage_png

    def _check_clip(self, clip: Path, probe: Path) -> str | None:
        self.runner.run(["ffmpeg", "-y", "-sseof", "-0.2", "-i", str(clip), "-update", "1", str(probe)])
        problem = verify_segment_clip(clip, probe)
        if problem:
            return problem
        samples = clip_qc.sample_frames(clip, probe.parent / "qc_frames" / probe.stem, self.runner)
        return clip_qc.first_blank(samples)

    def _segment_clip(
        self,
        script: EpisodeScript,
        tts: TtsResult,
        bible: WorldBible,
        segment: Segment,
        start: Path,
        silence: Path,
        work: Path,
        prompt: str | None = None,
    ) -> Path:
        duration = segment.end - segment.start
        frames = math.ceil(duration * FPS)
        prompt = prompt or talk_prompt(segment, script, bible)
        probe = work / f"seg_{segment.index:03d}_check.png"
        if segment.speaker is None:
            key = _digest("silent", segment.model_dump_json(), prompt, start.read_bytes())
            clip = work / f"seg_{segment.index:03d}_{key}.mp4"
            if clip.exists() and self._check_clip(clip, probe) is None:
                return clip
            start_name = self.client.upload(start, f"{key}_{start.name}")
            self._generate(
                clip,
                int(key[:8], 16),
                lambda seed: silent_workflow(start_name, prompt, frames, seed, self.talk_models),
                check=lambda p: self._check_clip(p, probe),
            )
            return clip

        padded = sum(chunk_lengths(frames)) / FPS
        audio = work / f"seg_{segment.index:03d}.wav"
        self.runner.run(
            [
                "ffmpeg", "-y", "-ss", f"{segment.start:.3f}", "-t", f"{duration:.3f}", "-i", str(tts.dialogue_wav),
                "-af", "apad", "-t", f"{padded:.3f}", "-ar", "16000", "-ac", "1", str(audio),
            ]
        )  # fmt: skip
        key = _digest(segment.model_dump_json(), prompt, start.read_bytes(), audio.read_bytes())
        clip = work / f"seg_{segment.index:03d}_{key}.mp4"
        if clip.exists() and self._check_clip(clip, probe) is None:
            return clip
        files = {"start_image": start, "audio": audio}
        if len(script.characters) > 1:
            mask, others = write_masks(work, script.characters, segment.speaker)
            files |= {"silence": silence, "mask": mask, "other_mask": others}
        names = {field: self.client.upload(path, f"{key}_{path.name}") for field, path in files.items()}

        def build(seed: int) -> dict[str, Any]:
            inputs = TalkInputs.model_validate({**names, "prompt": prompt, "frames": frames, "seed": seed})
            return talk_workflow(inputs, self.talk_models)

        self._generate(clip, int(key[:8], 16), build, check=lambda p: self._check_clip(p, probe))
        return clip

    def _generate(
        self,
        clip: Path,
        seed: int,
        build: Callable[[int], dict[str, Any]],
        check: Callable[[Path], str | None] | None = None,
    ) -> None:
        errors: list[str] = []
        rejected: str | None = None  # kind of the previous quality failure
        for attempt in range(ATTEMPTS):
            try:
                data = self.client.run(build(seed + attempt * SEED_STEP))
            except ComfyError as exc:
                errors.append(str(exc))
                _report_failure(clip, attempt + 1, str(exc))
                rejected = None
                continue
            partial = clip.with_suffix(".part")
            partial.write_bytes(data)
            if check is not None:
                problem = check(partial)
                if problem is not None:
                    partial.unlink(missing_ok=True)
                    errors.append(problem)
                    _report_failure(clip, attempt + 1, problem)
                    kind = clip_qc.failure_kind(problem)
                    if kind == rejected:  # a new seed did not help: the graph or its inputs are wrong
                        raise TalkVideoError(f"{clip.stem}: same failure twice, stopping early: {problem}")
                    rejected = kind
                    continue
            partial.replace(clip)
            return
        raise TalkVideoError(f"{clip.stem}: video generation failed {ATTEMPTS} times: {errors[-1]}")
