"""Reference-image engine for the Vườn Cừa cast and locations (pluggable backends)."""

from __future__ import annotations

import io
import json
import re
import textwrap
import time
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, Protocol

import httpx
from PIL import Image, ImageDraw, ImageFont, ImageOps
from pydantic import BaseModel

from vcu_studio.config import StudioConfig
from vcu_studio.core import character_looks
from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.core.models import Character, Location, WorldBible
from vcu_studio.engines import character_model as cm
from vcu_studio.engines import scene_angles as sa
from vcu_studio.engines import tam_ky_map
from vcu_studio.engines.asset_qc import angle_problem
from vcu_studio.engines.character_model import CharacterLockError
from vcu_studio.engines.sign_painter import paint_sign

# Look of the channel: 3D-animated anthropomorphic animals as rustic, funny Vietnamese villagers (the uncles and
# aunties of a xóm), inside a photographic Hương Trà village. FLUX ignores the negative prompt (cfg 1): everything
# wanted must be stated positively.
CHARACTER_STYLE = (
    "3D animated feature film character in a warm, funny Vietnamese countryside comedy: anthropomorphic animal with "
    "a big expressive comedic face and exaggerated funny expression, soft real fur texture, the body language of a "
    "middle-aged adult Vietnamese villager (slouching, small pot belly, sun-tanned, relaxed), worn everyday clothes "
    "with wrinkles and faded colours, rustic and humorous, cinematic lighting, sharp focus, 9:16 vertical"
)
# Hero pose = the character's running gag (data/world_bible.json), so the reference image already tells the joke.
HERO_ACTION: dict[str, str] = {
    "cau_vang": "squatting on a low red plastic stool that is visibly cracking under him, puffing out his chest and "
    "lecturing about the economy with one finger raised, a toothpick in his mouth, a glass of iced tea beside him",
    "meo_muop": "sitting on a red plastic stool with half-closed smug eyes, staring at a cheap old Android phone with "
    "a cracked screen showing a 0 dong flash sale, cracking a sunflower seed with his teeth",
    "ba_tam": "standing behind a wooden shop counter with reading glasses down her nose, eyes sparkling with greed at "
    "a bank-transfer notification on her phone, one paw guarding a bottle of fish sauce",
    "bac_truong_thon": "frozen in comic panic, glasses slipping off, sweat drops flying, shouting into his megaphone "
    "after hearing the district inspection team is coming",
    "anh_ba_shiper": "slumped on his old motorbike piled with parcels under the midday sun, sweating buckets, staring "
    "in despair at a phone showing a cancelled order",
    "den_dat_dai": "leaning back with legs crossed, grinning smugly while flashing a thick wad of cash, gold chain "
    "glinting, a fake land-plot map rolled under his arm",
    "cu_ti": "gripping a welding torch with welding goggles pushed up on his forehead, jealously peeking around a "
    "corner with narrowed eyes and puffed cheeks",
    "thay_giao_hung": "proudly presenting a single tiny wilted vegetable from his garden as if it were a prize, "
    "explaining a complicated chart on his laptop",
    "be_na": "livestreaming with an over-the-top surprised face and a peace sign, ring light glowing, phone held high",
    "chi_dau": "standing very straight and strict holding a clipboard, but blushing and sneaking a shy glance to the "
    "side",
}
# Every image derived from a locked master starts with this (FLUX Kontext edits the master, it does not redraw it).
KEEP_IDENTITY = (
    "Keep this exact same character: same face, same fur colours and markings, same hair, same outfit, same body "
    "proportions, same 3D animation style."
)
# Every camera angle of a location is edited from its scene master, so the place itself never changes.
STUDIO_BACKDROP = "plain flat light grey seamless studio background, soft even studio lighting"
HERO_BACKDROP = (
    "in a photorealistic real-world street scene of Huong Tra village, Vườn Cừa (Vuon Cua), Tam Ky, Quang Nam, "
    "Vietnam: an old lime-washed single-storey house with a mossy terracotta tile roof and green wooden shutters, the "
    "grey fissured trunk of a giant ancient sua tree, bare sandy ground, natural daylight"
)
SCENE_STYLE = (
    "photorealistic cinematic photograph of a real-world location, no people, no animals, natural light, "
    "35mm film look, 9:16 vertical"
)
STYLE_PREFIX = CHARACTER_STYLE  # kept for the prompt pack header
NEGATIVE = (
    "text, watermark, logo, deformed, extra limbs, extra fingers, blurry, low quality, flat 2d, anime, sketch, "
    "lineart, cel shading, human face on animal, creepy uncanny realistic animal face"
)
_STYLE_TAGS = re.compile(r"(,\s*(photorealistic( cinematic)?\s*)?9:16\s*)+$")
SCENE_NEGATIVE = (
    "cartoon, anime, 3d render, CGI, plastic skin, overly saturated neon colors, modern skyscrapers, "
    "wide asphalt highway, western architecture, blurry, distorted hands, extra limbs, watermark, logo, "
    "chinese characters, kanji, hanzi, chinese calligraphy, chinese temple gate"
)
# Name boards whose lettering is repainted after generation (engines/sign_painter).
SCENE_SIGNS = {"cong_lang_bang_tin": "HƯƠNG TRÀ"}
# FLUX invents Chinese characters on gates and banners unless told otherwise (and FLUX-dev ignores negatives at cfg 1).
VIETNAMESE_SIGNS = (
    "Any visible signs, banners and notices are written in Vietnamese with Latin letters and diacritics, "
    "never Chinese characters"
)
# Real-world anchor: Vườn Cừa is the ancient-tree garden of Hương Trà village (phường Hòa Hương, Tam Kỳ) on the Tam Kỳ
# river. Distilled from press photos in assets/references/huong_tra/ (see README there for sources).
HUONG_TRA_LOOK = (
    "set in the real Huong Tra village (Vuon Cua ancient-tree garden), Hoa Huong ward, Tam Ky, Quang Nam, Vietnam: "
    "centuries-old giant sua (yellow-flower rosewood) trees with dark grey deeply fissured bark, moss and epiphytic "
    "ferns, trunks splitting into several leaning limbs whose crowns arch over the lane; ancient banyan trees with "
    "twisted grey roots sprawling above bare sandy earth; patchy grass, stone-faced river embankment, narrow "
    "concrete village lane; old single-storey houses with terracotta tile roofs, white and pale yellow lime-washed "
    "walls, green wooden shutters, tall areca palms and banana clumps"
)
SCENE_PROMPTS: dict[str, str] = {
    "quan_tra_da_dau_ngo": (
        "A tiny roadside iced-tea stall at the head of a lane in Huong Tra village, Tam Ky: a low stainless steel table "
        "and red and blue plastic stools on bare sandy ground in the deep shade of a giant ancient sua tree, beside an "
        "old lime-washed single-storey house with a mossy terracotta roof. On the table an aluminium kettle, glasses of "
        "iced tea, a plate of sunflower seeds and an old smartphone. Colourful triangle bunting strung between trees, "
        "a carved wooden street sign on a post. Dappled late-morning sunlight."
    ),
    "tap_hoa_ba_tam": (
        "A small old village grocery store at the three-way junction of Huong Tra village, Tam Ky: open wooden-shuttered "
        "front of a lime-washed single-storey house with terracotta roof tiles, strips of snack packets and shampoo "
        "sachets hanging from the eaves, stacked cartons of instant noodles, fish-sauce bottles and woven bamboo baskets. "
        "A weathered wooden counter with a thick handwritten debt ledger and a blue ballpoint pen tied with string. "
        "Areca palms and an ancient sua tree trunk at the corner, soft late-afternoon light."
    ),
    "cong_lang_bang_tin": (
        "The village gate and culture bulletin corner of Huong Tra village, Tam Ky: a modest whitewashed concrete gate "
        'whose arched red name board reads "HƯƠNG TRÀ" in large yellow Vietnamese letters, a grey metal ward '
        "loudspeaker on a utility pole, a glass-fronted notice board pinned with Vietnamese land-planning and residents-meeting notices, carved wooden direction signs on posts, colourful triangle "
        "bunting, under the arching crowns of centuries-old sua trees lining the narrow concrete lane. Bright overcast "
        "daylight."
    ),
    "kho_livestream_be_na": (
        "Inside an old converted storage room of a lime-washed village house in Huong Tra village, Tam Ky: worn "
        "pale-yellow plaster walls, dark wooden ceiling beams under terracotta tiles, stacks of brown shipping cartons, "
        "clothing racks, a glowing LED ring light on a tripod and a pastel pink backdrop curtain. Through the open green "
        "wooden window: areca palms and the grey trunk of an ancient sua tree in bright tropical sunlight."
    ),
    "xuong_han_cu_ti": (
        "A rustic welding workshop at the end of a lane in Huong Tra village, Tam Ky: a corrugated-iron lean-to roof on "
        "steel poles against an old lime-washed brick wall, a cluttered workbench with welding machine, gas cylinders, "
        "steel pipes and angle grinder, sparks on the concrete floor, a parked old motorbike. Behind it banana clumps, "
        "areca palms and a giant banyan tree with twisted grey roots. Warm golden-hour light."
    ),
    "vuon_rau_thay_hung": (
        "A teacher's backyard vegetable garden in Huong Tra village, Tam Ky: neat raised beds of leafy greens and herbs, "
        "a small home-made hydroponic rack of white PVC pipes, bamboo trellises of bottle gourds, a clay water jar and "
        "a red-brick well, a lime-washed house with terracotta roof and green shutters at the back, banana clumps and "
        "areca palms, shaded by the canopy of an ancient sua tree. Soft morning light."
    ),
    "bai_dat_quy_hoach_bo_de": (
        "The riverside embankment at the edge of Huong Tra village where the Tam Ky river meets the Ban Thach and "
        "Truong Giang rivers: a grassy dike slope faced with grey stone, giant banyan trees whose roots hang down to the "
        "dark green water, a sandbar, a wooden fishing boat moored by the bank. On the bare earth lot newly hammered "
        "white-and-red concrete boundary stakes and a faded handwritten 'Dat Nen Gia Re' sign. Sunset with warm orange "
        "and soft purple clouds reflected on the river."
    ),
    "quan_nhau_ven_song": (
        "A cheap open-air riverside drinking spot on the bank of the Tam Ky river in Huong Tra village, Tam Ky: low "
        "plastic tables and small red plastic stools on a concrete terrace, crates of local beer, a bubbling hotpot of "
        "river fish on a gas burner, a plate of snails, peanuts and grilled dried squid, strings of round bulb lights "
        "hanging from a big tropical almond tree, a corrugated-iron roof over a lime-washed kitchen shack. The dark "
        "river and moored wooden boats behind. Warm early-evening light, blue dusk sky."
    ),
    "quan_karaoke_xom": (
        "A homely village karaoke room converted from an old single-storey house in Huong Tra village, Tam Ky: colour "
        "changing LED strip lights in pink, purple and blue, a big flat-screen TV showing karaoke lyrics, two huge "
        "speaker cabinets, wireless microphones, a worn brown leatherette sofa, a low glass table with a fruit platter, "
        "sunflower seeds and beer cans, lime-washed walls with a faded floral wallpaper strip and a mirror disco ball. "
        "Through the doorway: a dark village lane and an areca palm."
    ),
    "ben_song_tam_ky": (
        "A small boat landing on the Tam Ky river bank at the edge of Huong Tra village, Tam Ky: a stone-faced embankment "
        "with worn concrete steps down to the calm green water, wooden fishing boats and a round basket boat moored to "
        "bamboo poles, fishing nets drying on stakes, giant banyan trees whose aerial roots hang down to the water, a "
        "long concrete bridge and the far bank of coconut and areca palms in the distance. Soft golden late-afternoon "
        "light reflected on the river."
    ),
    "cho_sang_huong_tra": (
        "A small early-morning village market along the lane of Huong Tra village, Tam Ky: low wooden stalls and "
        "tarpaulin awnings, baskets of leafy greens, herbs and chillies, trays of fresh river fish and shrimp, a "
        "noodle-soup stall with a steaming pot, conical leaf hats, parked motorbikes loaded with produce, lime-washed "
        "houses with terracotta roofs behind, under the arching crowns of ancient sua trees. Hazy soft sunrise light."
    ),
    "quan_cafe_vong": (
        "A rustic hammock cafe in a garden of Huong Tra village, Tam Ky: rows of colourful nylon hammocks strung under "
        "a thatched palm-leaf roof on wooden posts, small low tables with Vietnamese phin coffee filters dripping into "
        "glasses of iced coffee, a television on the wall showing football, a cooler box and a pile of plastic stools, "
        "surrounded by areca palms, banana clumps and a lime-washed house. Dappled midday shade."
    ),
    "quan_mi_quang_com_ga": (
        "A humble breakfast eatery famous for Tam Ky food in Huong Tra village, Tam Ky: open front of a lime-washed "
        "single-storey house with terracotta roof, a wooden table with steaming bowls of mi Quang yellow noodles with "
        "shrimp, pork and peanuts, plates of Tam Ky chicken rice with shredded chicken and herbs, toasted sesame rice "
        "crackers, a basket of fresh greens and a jar of chilli, aluminium pots on a charcoal stove, a hand-painted "
        "menu board. Fresh morning sunlight."
    ),
    "san_dinh_lang": (
        "The brick courtyard in front of the old communal house of Huong Tra village, Tam Ky: a traditional Vietnamese "
        "dinh with curved mossy terracotta roofs, dragon ornaments on the ridge and red lacquered pillars, a tall flag "
        "pole with a red flag, a volleyball net stretched across the worn brick yard, plastic chairs stacked for a "
        "village meeting, giant ancient sua and banyan trees around the edge. Bright clear afternoon light."
    ),
}
# Who the character is, without any setting: keyframes drop them into a specific Hương Trà location instead.
CHARACTER_APPEARANCE: dict[str, str] = {
    "cau_vang": "anthropomorphic fawn short-haired Chihuahua dog with neat middle-parted black hair, wearing a white tank top, dark blue "
    "shorts and blue honeycomb sandals",
    "meo_muop": "anthropomorphic lean striped ginger tabby cat with a round black bowl-cut fringe of hair, wearing an olive green tank top, beige "
    "shorts and brown slide sandals",
    "ba_tam": "anthropomorphic chubby Corgi dog wearing a traditional Vietnamese floral cotton pajama set and a striped "
    "apron, holding a thick handwritten debt ledger notebook",
    "bac_truong_thon": "anthropomorphic senior Pug dog with reading glasses perched on the nose, wearing a tucked-in "
    "beige short-sleeve button-up shirt, holding a vintage megaphone",
    "anh_ba_shiper": "anthropomorphic Husky dog with a goofy expression, wearing a faded green delivery driver helmet "
    "and a sun-protection jacket",
    "den_dat_dai": "anthropomorphic black Vietnamese village dog with slicked-back shiny hair, wearing a tight "
    "counterfeit designer polo shirt tucked into black trousers with a shiny belt buckle, pointed leather shoes, a "
    "thick gold chain necklace and flashy sunglasses",
    "cu_ti": "anthropomorphic lean Vietnamese yellow dog wearing oil-stained blue mechanic workwear and a checkered "
    "scarf around the neck, honest earnest expression",
    "thay_giao_hung": "anthropomorphic Siamese cat wearing round wire-rimmed glasses and a slightly worn white "
    "button-up shirt with rolled sleeves, holding an old sticker-covered laptop",
    "be_na": "anthropomorphic chubby white British Shorthair cat wearing a pink bunny-ear headband and a floral "
    "Korean-style dress, holding a smartphone on a mini ring-light selfie stick",
    "chi_dau": "anthropomorphic young Calico cat with a neat ponytail, wearing a light blue youth union shirt under a "
    "partially zipped sun jacket, with a crossbody canvas bag of documents",
}

CHARACTER_APPEARANCE.update(character_looks.LOOKS)

# The ancient sưa trees define Hương Trà: bare silver in winter, golden blossom late March-April, green in summer.
Season = Literal["spring_bloom", "summer", "winter"]
SEASON_LOOK: dict[str, str] = {
    "spring_bloom": "Late-March sua blossom season: the ancient sua crowns covered in clouds of bright golden-yellow "
    "flowers, fallen yellow petals scattered on the ground and drifting in the breeze, fresh light-green leaves, "
    "warm golden sunlight.",
    "summer": "Summer: dense fresh green feathery sua foliage forming a cool shady canopy over the lane, dappled "
    "sunlight.",
    "winter": "Late winter: the ancient sua trees completely leafless, bare skeletal silver-grey branches against a "
    "pale overcast sky, soft diffuse light, cool fresh air.",
}

DEFAULT_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
]


ANGLE_ATTEMPTS = 3
SEED_STEP = 1000


class ImageGenError(Exception):
    pass


class ImageRequest(BaseModel):
    id: str
    kind: Literal["character", "scene", "model", "keyframe", "angle"]
    shot: str
    title: str
    prompt: str
    negative: str
    seed: int
    out_path: str
    width: int = 1080
    height: int = 1920
    gen_width: int = 832
    gen_height: int = 1472
    # Project-relative locked master this image is derived from (FLUX Kontext); None = text-to-image.
    reference: str | None = None
    # Exact Vietnamese name repainted onto the scene's red name board (FLUX cannot spell diacritics).
    sign_text: str | None = None


class GeneratedAsset(BaseModel):
    request: ImageRequest
    path: Path
    generated: bool
    blocked: bool = False  # derived from a master that is not locked yet
    warning: str | None = None  # quality gate still failing after every re-roll


class ImageBackend(Protocol):
    name: str

    def generate(self, request: ImageRequest) -> Path: ...


class HttpClient(Protocol):
    def post_json(self, url: str, payload: dict[str, Any]) -> dict[str, Any]: ...
    def get_json(self, url: str) -> dict[str, Any]: ...
    def get_bytes(self, url: str, params: dict[str, str]) -> bytes: ...
    def post_file(self, url: str, filename: str, data: bytes) -> dict[str, Any]: ...


# ----------------------------------------------------------------- prompt pack
def _seed(asset_id: str, shot: str) -> int:
    return zlib.crc32(f"{asset_id}:{shot}".encode()) % 2**31


def character_subject(seed_prompt: str) -> str:
    """Drop trailing 'photorealistic ... 9:16' tags from a bible seed prompt; the style comes from CHARACTER_STYLE."""
    return _STYLE_TAGS.sub("", seed_prompt.strip())


def midjourney_prompt(request: ImageRequest) -> str:
    """Same request as a Midjourney command line (manual use: Midjourney has no public API)."""
    return f"{request.prompt} --ar 9:16 --style raw --v 7 --no {request.negative} --seed {request.seed}"


def appearance_of(character: Character) -> str:
    return CHARACTER_APPEARANCE.get(character.id) or character_subject(character.seed_prompt)


def season_for_month(month: int) -> Season:
    if month in (3, 4):
        return "spring_bloom"
    if 5 <= month <= 10:
        return "summer"
    return "winter"


def resolve_season(season: str, month: int) -> Season:
    if season == "auto":
        return season_for_month(month)
    if season not in SEASON_LOOK:
        raise ImageGenError(f"unknown season '{season}' (use auto|spring_bloom|summer|winter)")
    return season  # type: ignore[return-value]


def keyframe_path(location_id: str, character_id: str) -> str:
    return f"assets/keyframes/{location_id}/{character_id}.png"


def _derived(c: Character, shot: str, prompt: str, out: str, square: bool = False) -> ImageRequest:
    """An image edited from the character's locked master (FLUX Kontext), never redrawn from text alone."""
    size = {"width": 1080, "height": 1080, "gen_width": 1024, "gen_height": 1024} if square else {}
    return ImageRequest(
        id=c.id,
        kind="model",
        shot=shot,
        title=c.name,
        prompt=f"{KEEP_IDENTITY} {prompt} The character: {appearance_of(c)}. Style: {CHARACTER_STYLE}.",
        negative=NEGATIVE,
        seed=_seed(c.id, shot),
        out_path=out,
        reference=cm.master_path(c.id),
        **size,
    )


def _master_style(character_id: str) -> str:
    return character_looks.CAST_STYLE if character_id in character_looks.LOOKS else CHARACTER_STYLE


def _scene_prompt(loc: Location, season_look: str) -> tuple[str, str]:
    """Master picture of a location: later places follow their map zone, the original village keeps its prompt."""
    head = f"{SCENE_STYLE}, empty establishing scene with no characters, wide shot with open space in the lower half"
    place = tam_ky_map.PLACES.get(loc.id)
    if place is None:
        desc = SCENE_PROMPTS.get(loc.id, f"{loc.name}. {loc.description}")
        return f"{head} for characters, {desc} {HUONG_TRA_LOOK}. {season_look} {VIETNAMESE_SIGNS}.", SCENE_NEGATIVE
    zone = tam_ky_map.ZONES[place.zone]
    season = f" {season_look}" if zone.village_season else ""
    return f"{head} for characters, {place.prompt} {zone.look}.{season} {tam_ky_map.NO_TEXT}.", zone.negative


def build_requests(
    bible: WorldBible,
    only: str | None = None,
    ids: list[str] | None = None,
    locations: list[str] | None = None,
    season: str = "summer",
) -> list[ImageRequest]:
    if only not in (None, "masters", "model", "scenes", "angles", "keyframes"):
        raise ImageGenError("--only must be 'masters', 'model', 'scenes', 'angles' or 'keyframes'")
    if season not in SEASON_LOOK:
        raise ImageGenError(f"unknown season '{season}' (use spring_bloom|summer|winter)")
    known = {c.id for c in bible.characters} | {loc.id for loc in bible.locations}
    for asset_id in ids or []:
        if asset_id not in known:
            raise ImageGenError(f"unknown id: {asset_id}")
    loc_ids = {loc.id for loc in bible.locations}
    for loc_id in locations or []:
        if loc_id not in loc_ids:
            raise ImageGenError(f"unknown location: {loc_id}")
    season_look = SEASON_LOOK[season]
    reqs: list[ImageRequest] = []
    if only in (None, "masters"):
        for c in bible.characters:
            reqs.append(
                ImageRequest(
                    id=c.id,
                    kind="character",
                    shot="master",
                    title=c.name,
                    prompt="Official character model sheet master reference: exactly one character, full-body front "
                    "view standing straight in a relaxed neutral A-pose, arms slightly away from the body, facing the "
                    "camera, the whole body visible from the top of the head to the feet with margin, no props, "
                    f"{STUDIO_BACKDROP}. The character: {appearance_of(c)}. Style: {_master_style(c.id)}.",
                    negative=NEGATIVE,
                    seed=_seed(c.id, "master"),
                    out_path=cm.master_path(c.id),
                )
            )
    if only in (None, "model"):
        for c in bible.characters:
            for angle, view in cm.ANGLES.items():
                reqs.append(
                    _derived(
                        c,
                        f"angle_{angle}",
                        f"Turn the character to a {view}. Full body from the top of the head to the feet, "
                        f"{cm.ANGLE_POSES.get(angle, 'same relaxed neutral pose')}, {STUDIO_BACKDROP}.",
                        cm.part_path(c.id, "angle", angle),
                    )
                )
            for expr, face in cm.EXPRESSIONS.items():
                reqs.append(
                    _derived(
                        c,
                        f"expr_{expr}",
                        f"Close-up head-and-shoulders portrait facing the camera with a clearly {face} facial "
                        f"expression, {STUDIO_BACKDROP}.",
                        cm.part_path(c.id, "expr", expr),
                        square=True,
                    )
                )
            for face, view in cm.FACE_ANGLES.items():
                reqs.append(
                    _derived(
                        c,
                        f"face_{face}",
                        f"Close-up of the head only, {view}, calm neutral expression, every detail of the face, fur "
                        f"and hair sharp, {STUDIO_BACKDROP}.",
                        cm.part_path(c.id, "face", face),
                        square=True,
                    )
                )
            for mouth, shape in cm.VISEMES.items():
                reqs.append(
                    _derived(
                        c,
                        f"mouth_{mouth}",
                        f"Close-up of the head facing the camera, {shape}, everything else unchanged, {STUDIO_BACKDROP}.",
                        cm.part_path(c.id, "mouth", mouth),
                        square=True,
                    )
                )
            reqs.append(
                _derived(
                    c,
                    "hero",
                    f"New full-body shot: {HERO_ACTION.get(c.id, 'in a funny everyday pose')}, {HERO_BACKDROP}.",
                    f"assets/characters/{c.id}.png",
                )
            )
    if only in (None, "scenes"):
        for loc in bible.locations:
            prompt, negative = _scene_prompt(loc, season_look)
            reqs.append(
                ImageRequest(
                    id=loc.id,
                    kind="scene",
                    shot="master",
                    title=loc.name,
                    prompt=prompt,
                    negative=negative,
                    seed=_seed(loc.id, "master"),
                    out_path=loc.scene_image,
                    sign_text=SCENE_SIGNS.get(loc.id),
                )
            )
    if only in (None, "angles"):
        for loc in bible.locations:
            for angle in sa.ANGLES:
                reqs.append(
                    ImageRequest(
                        id=loc.id,
                        kind="angle",
                        shot=f"angle_{angle}",
                        title=loc.name,
                        prompt=sa.POSES[angle],
                        negative=SCENE_NEGATIVE,
                        seed=_seed(loc.id, f"angle_{angle}"),
                        out_path=sa.angle_path(loc.id, angle),
                        reference=loc.scene_image,
                    )
                )
    if only == "keyframes":
        for loc in bible.locations:
            if locations and loc.id not in locations:
                continue
            place = SCENE_PROMPTS.get(loc.id, f"{loc.name}. {loc.description}")
            for c in bible.characters:
                reqs.append(
                    ImageRequest(
                        id=c.id,
                        kind="keyframe",
                        shot=loc.id,
                        title=f"{c.name} @ {loc.name}",
                        prompt=f"{KEEP_IDENTITY} Medium shot of this one character, naturally posed and interacting "
                        f"with the place, in this exact real location: {place} {HUONG_TRA_LOOK}. {season_look} {VIETNAMESE_SIGNS}. "
                        f"The character: {appearance_of(c)}. Style: {CHARACTER_STYLE}.",
                        negative=NEGATIVE,
                        seed=_seed(c.id, "hero"),
                        out_path=keyframe_path(loc.id, c.id),
                        reference=cm.master_path(c.id),
                    )
                )
    if ids:
        reqs = [r for r in reqs if r.id in ids]
    return reqs


def write_prompt_pack(bible: WorldBible, path: Path, season: str = "summer") -> None:
    pack = {
        "channel": bible.channel_name,
        "village": bible.village_name,
        "season": season,
        "style_prefix": STYLE_PREFIX,
        "negative": NEGATIVE,
        "scene_negative": SCENE_NEGATIVE,
        "requests": [
            {**r.model_dump(), "midjourney": midjourney_prompt(r)} for r in build_requests(bible, season=season)
        ],
    }
    atomic_write_text(path, json.dumps(pack, ensure_ascii=False, indent=2) + "\n")


# --------------------------------------------------------------------- backends
def _load_font(candidates: list[str], size: int, loader: Callable[[str, int], Any]) -> Any:
    for candidate in candidates:
        if Path(candidate).exists():
            try:
                return loader(candidate, size)
            except OSError:
                continue
    return ImageFont.load_default(size)


class PlaceholderBackend:
    """Draws a labelled gradient card so the asset frame exists before real images are generated."""

    name = "placeholder"

    def __init__(
        self,
        root: Path,
        font_candidates: list[str] | None = None,
        font_loader: Callable[[str, int], Any] = ImageFont.truetype,
    ) -> None:
        self.root = root
        self.font_candidates = DEFAULT_FONTS if font_candidates is None else font_candidates
        self.font_loader = font_loader

    def generate(self, request: ImageRequest) -> Path:
        w, h = request.width, request.height
        base = zlib.crc32(request.id.encode())
        top = (40 + base % 80, 60 + (base >> 8) % 80, 50 + (base >> 16) % 80)
        img = Image.new("RGB", (w, h), top)
        draw = ImageDraw.Draw(img)
        for y in range(h):
            k = y / h
            draw.line([(0, y), (w, y)], fill=(int(top[0] + 120 * k), int(top[1] + 90 * k), int(top[2] + 40 * k)))
        big = _load_font(self.font_candidates, 84, self.font_loader)
        small = _load_font(self.font_candidates, 34, self.font_loader)
        draw.text((60, 120), "\n".join(textwrap.wrap(request.title, 16)), fill="white", font=big)
        draw.text((60, 420), f"{request.kind} / {request.shot}\n{request.id}", fill=(255, 220, 120), font=small)
        draw.text((60, 560), "\n".join(textwrap.wrap(request.prompt, 48)[:18]), fill=(235, 235, 235), font=small)
        draw.text((60, h - 180), "PLACEHOLDER\nrun: vcu assets generate --backend comfyui", fill="white", font=small)
        out = self.root / request.out_path
        out.parent.mkdir(parents=True, exist_ok=True)
        img.save(out)
        return out


class HttpxClient:
    def __init__(self, transport: httpx.BaseTransport | None = None, timeout: float = 60.0) -> None:
        self._client = httpx.Client(transport=transport, timeout=timeout)

    def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        try:
            response = self._client.request(method, url, **kwargs)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ImageGenError(f"HTTP error: {exc}") from exc
        return response

    def post_json(self, url: str, payload: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = self._request("POST", url, json=payload).json()
        return result

    def get_json(self, url: str) -> dict[str, Any]:
        result: dict[str, Any] = self._request("GET", url).json()
        return result

    def get_bytes(self, url: str, params: dict[str, str]) -> bytes:
        return self._request("GET", url, params=params).content

    def post_empty(self, url: str, payload: dict[str, Any]) -> None:
        self._request("POST", url, json=payload)

    def post_file(self, url: str, filename: str, data: bytes) -> dict[str, Any]:
        files = {"image": (filename, data, "image/png")}
        result: dict[str, Any] = self._request("POST", url, files=files, data={"overwrite": "true"}).json()
        return result


ComfyModel = Literal["flux", "sdxl"]


def _sdxl_workflow(request: ImageRequest, checkpoint: str) -> dict[str, Any]:
    """Minimal SDXL txt2img graph for ComfyUI."""
    return {
        "3": {
            "class_type": "KSampler",
            "inputs": {
                "seed": request.seed,
                "steps": 28,
                "cfg": 6.5,
                "sampler_name": "dpmpp_2m",
                "scheduler": "karras",
                "denoise": 1.0,
                "model": ["4", 0],
                "positive": ["6", 0],
                "negative": ["7", 0],
                "latent_image": ["5", 0],
            },
        },
        "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": checkpoint}},
        "5": {
            "class_type": "EmptyLatentImage",
            "inputs": {"width": request.gen_width, "height": request.gen_height, "batch_size": 1},
        },
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": request.prompt, "clip": ["4", 1]}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"text": request.negative, "clip": ["4", 1]}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "vcu", "images": ["8", 0]}},
    }


def _flux_workflow(request: ImageRequest, checkpoint: str) -> dict[str, Any]:
    """FLUX.1 txt2img from an all-in-one fp8 checkpoint (fits 12 GB VRAM). Flux ignores negatives (cfg 1)."""
    wf = _sdxl_workflow(request, checkpoint)
    wf["3"]["inputs"].update(
        steps=4 if "schnell" in checkpoint else 20,
        cfg=1.0,
        sampler_name="euler",
        scheduler="simple",
        positive=["35", 0],
    )
    wf["5"]["class_type"] = "EmptySD3LatentImage"
    wf["7"]["inputs"]["text"] = ""
    wf["35"] = {"class_type": "FluxGuidance", "inputs": {"guidance": 3.5, "conditioning": ["6", 0]}}
    return wf


def build_workflow(request: ImageRequest, checkpoint: str, model: str = "flux") -> dict[str, Any]:
    if model == "flux":
        return _flux_workflow(request, checkpoint)
    if model == "sdxl":
        return _sdxl_workflow(request, checkpoint)
    raise ImageGenError(f"unknown ComfyUI model '{model}' (use flux|sdxl)")


class KontextModels(BaseModel):
    """FLUX.1 Kontext weights (`scripts/vcu-container.sh models kontext`): image-conditioned, identity-preserving."""

    unet: str = "flux1-dev-kontext_fp8_scaled.safetensors"
    clip_l: str = "clip_l.safetensors"
    t5: str = "t5xxl_fp8_e4m3fn.safetensors"
    vae: str = "ae.safetensors"


def kontext_workflow(request: ImageRequest, image_name: str, models: KontextModels) -> dict[str, Any]:
    """FLUX Kontext graph: the uploaded locked master is the reference latent, the prompt says what changes."""
    return {
        "10": {"class_type": "UNETLoader", "inputs": {"unet_name": models.unet, "weight_dtype": "default"}},
        "11": {
            "class_type": "DualCLIPLoader",
            "inputs": {"clip_name1": models.clip_l, "clip_name2": models.t5, "type": "flux"},
        },
        "12": {"class_type": "VAELoader", "inputs": {"vae_name": models.vae}},
        "20": {"class_type": "LoadImage", "inputs": {"image": image_name}},
        "21": {"class_type": "FluxKontextImageScale", "inputs": {"image": ["20", 0]}},
        "22": {"class_type": "VAEEncode", "inputs": {"pixels": ["21", 0], "vae": ["12", 0]}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": request.prompt, "clip": ["11", 0]}},
        "23": {"class_type": "ReferenceLatent", "inputs": {"conditioning": ["6", 0], "latent": ["22", 0]}},
        "35": {"class_type": "FluxGuidance", "inputs": {"guidance": 2.5, "conditioning": ["23", 0]}},
        "7": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["6", 0]}},
        "5": {
            "class_type": "EmptySD3LatentImage",
            "inputs": {"width": request.gen_width, "height": request.gen_height, "batch_size": 1},
        },
        "3": {
            "class_type": "KSampler",
            "inputs": {
                "seed": request.seed,
                "steps": 20,
                "cfg": 1.0,
                "sampler_name": "euler",
                "scheduler": "simple",
                "denoise": 1.0,
                "model": ["10", 0],
                "positive": ["35", 0],
                "negative": ["7", 0],
                "latent_image": ["5", 0],
            },
        },
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["12", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "vcu", "images": ["8", 0]}},
    }


class CameraModels(BaseModel):
    """Qwen-Image-Edit 2511 + multiple-angles LoRA (`scripts/vcu-container.sh models angles`), Apache-2.0."""

    unet: str = "qwen_image_edit_2511_fp8mixed.safetensors"
    clip: str = "qwen_2.5_vl_7b_fp8_scaled.safetensors"
    vae: str = "qwen_image_vae.safetensors"
    speed_lora: str = "Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors"
    angle_lora: str = "qwen-image-edit-2511-multiple-angles-lora.safetensors"
    # Default = 4-step Lightning. Measured on the RTX 3060: full sampling took ~10 min an angle (4 steps: ~52 s) and
    # drifted further from the master (European buildings, a lost bridge in the side view).
    accurate: bool = False
    accurate_steps: int = 32
    accurate_cfg: float = 4.0


CAMERA_NEGATIVE_EXTRA = "different building, changed layout, extra objects, missing objects, warped perspective"


def camera_workflow(request: ImageRequest, image_name: str, models: CameraModels) -> dict[str, Any]:
    """Move the virtual camera around the place in the uploaded picture (Qwen-Image-Edit + multiple-angles LoRA)."""

    def node(class_type: str, **inputs: Any) -> dict[str, Any]:
        return {"class_type": class_type, "inputs": inputs}

    def text(prompt: str) -> dict[str, Any]:
        return node("TextEncodeQwenImageEditPlus", clip=["11", 0], vae=["12", 0], image1=["21", 0], prompt=prompt)

    def method(conditioning: str) -> dict[str, Any]:
        return node(
            "FluxKontextMultiReferenceLatentMethod",
            conditioning=[conditioning, 0],
            reference_latents_method="index_timestep_zero",
        )

    # fast mode distils the model into 4 steps; accurate mode samples fully, so the layout of the master is kept
    angle_in = "10"
    graph: dict[str, Any] = {"10": node("UNETLoader", unet_name=models.unet, weight_dtype="default")}
    if not models.accurate:
        graph["13"] = node("LoraLoaderModelOnly", model=[angle_in, 0], lora_name=models.speed_lora, strength_model=1.0)
        angle_in = "13"
    graph["14"] = node(
        "LoraLoaderModelOnly",
        model=[angle_in, 0],
        lora_name=models.angle_lora,
        strength_model=1.0 if models.accurate else 0.9,
    )
    negative = f"{request.negative}, {CAMERA_NEGATIVE_EXTRA}" if models.accurate else ""
    graph.update(
        {
            "15": node("ModelSamplingAuraFlow", model=["14", 0], shift=3.1),
            "16": node("CFGNorm", model=["15", 0], strength=1.0),
            "11": node("CLIPLoader", clip_name=models.clip, type="qwen_image"),
            "12": node("VAELoader", vae_name=models.vae),
            "20": node("LoadImage", image=image_name),
            "21": node("FluxKontextImageScale", image=["20", 0]),
            "6": text(request.prompt),
            "7": text(negative),
            "23": method("6"),
            "24": method("7"),
            "5": node("EmptySD3LatentImage", width=request.gen_width, height=request.gen_height, batch_size=1),
            "3": node(
                "KSampler",
                model=["16", 0],
                positive=["23", 0],
                negative=["24", 0],
                latent_image=["5", 0],
                seed=request.seed,
                steps=models.accurate_steps if models.accurate else 4,
                cfg=models.accurate_cfg if models.accurate else 1.0,
                sampler_name="euler",
                scheduler="simple",
                denoise=1.0,
            ),
            "8": node("VAEDecode", samples=["3", 0], vae=["12", 0]),
            "9": node("SaveImage", filename_prefix="vcu", images=["8", 0]),
        }
    )
    return graph


class ComfyUIBackend:
    """Zero-cost local backend: a ComfyUI server running in the `vcu-studio` container on the RTX 3060."""

    name = "comfyui"

    def __init__(
        self,
        root: Path,
        url: str,
        http: HttpClient,
        checkpoint: str = "flux1-dev-fp8.safetensors",
        model: ComfyModel = "flux",
        kontext: KontextModels | None = None,
        sleep: Callable[[float], None] = time.sleep,
        max_polls: int = 1800,  # 30 min: Kontext images take ~3 min and other prompts may be queued ahead
        poll_interval: float = 1.0,
    ) -> None:
        self.root, self.url, self.http, self.checkpoint = root, url.rstrip("/"), http, checkpoint
        self.model: ComfyModel = model
        self.kontext = kontext or KontextModels()
        self.camera = CameraModels()
        self.sleep, self.max_polls, self.poll_interval = sleep, max_polls, poll_interval

    def _workflow(self, request: ImageRequest) -> dict[str, Any]:
        if request.reference is None:
            return build_workflow(request, self.checkpoint, self.model)
        ref = self.root / request.reference
        if not ref.exists():
            raise ImageGenError(f"reference image missing: {request.reference}")
        up = self.http.post_file(f"{self.url}/upload/image", f"{request.id}__{ref.name}", ref.read_bytes())
        name = f"{up['subfolder']}/{up['name']}" if up.get("subfolder") else str(up["name"])
        if request.kind == "angle":
            return camera_workflow(request, name, self.camera)
        return kontext_workflow(request, name, self.kontext)

    def generate(self, request: ImageRequest) -> Path:
        resp = self.http.post_json(f"{self.url}/prompt", {"prompt": self._workflow(request)})
        prompt_id = resp.get("prompt_id")
        if not prompt_id:
            raise ImageGenError("ComfyUI returned no prompt_id")
        for _ in range(self.max_polls):
            history = self.http.get_json(f"{self.url}/history/{prompt_id}")
            if prompt_id in history:
                break
            self.sleep(self.poll_interval)
        else:
            raise ImageGenError(f"timeout waiting for ComfyUI prompt {prompt_id}")
        outputs = history[prompt_id]["outputs"]
        images = [im for node in outputs.values() for im in node.get("images", [])]
        if not images:
            raise ImageGenError("ComfyUI produced no image")
        data = self.http.get_bytes(
            f"{self.url}/view", {k: str(images[0][k]) for k in ("filename", "subfolder", "type")}
        )
        try:
            img = Image.open(io.BytesIO(data))
            fitted = ImageOps.fit(img.convert("RGB"), (request.width, request.height))
        except OSError as exc:
            raise ImageGenError(f"cannot decode ComfyUI image: {exc}") from exc
        out = self.root / request.out_path
        out.parent.mkdir(parents=True, exist_ok=True)
        fitted.save(out)
        return out


def make_backend(name: str, root: Path, cfg: StudioConfig) -> ImageBackend:
    if name == "placeholder":
        return PlaceholderBackend(root)
    if name == "illustrated":
        from vcu_studio.engines.illustrator import IllustratedBackend

        return IllustratedBackend(root)
    if name == "comfyui":
        return ComfyUIBackend(
            root,
            cfg.comfyui_url,
            HttpxClient(),
            checkpoint=cfg.comfyui_checkpoint,
            model=cfg.comfyui_model,
            kontext=KontextModels(
                unet=cfg.comfyui_kontext_unet, clip_l=cfg.comfyui_clip_l, t5=cfg.comfyui_t5, vae=cfg.comfyui_vae
            ),
        )
    raise ImageGenError(f"unknown backend '{name}' (use illustrated|placeholder|comfyui)")


def generate_assets(
    requests: list[ImageRequest], backend: ImageBackend, root: Path, overwrite: bool = False
) -> list[GeneratedAsset]:
    """Locked masters are never regenerated; derived images need a locked, untampered master (else `blocked`)."""
    locks = cm.load_locks(root)
    try:
        for cid in sorted({r.id for r in requests if r.kind != "angle" and r.reference is not None and r.id in locks}):
            cm.verify_lock(root, cid)
    except CharacterLockError as exc:
        raise ImageGenError(str(exc)) from exc
    results: list[GeneratedAsset] = []
    composed: set[str] = set()
    angled: dict[str, str] = {}
    for req in requests:
        target = root / req.out_path
        # a camera angle needs its scene master on disk; a character image needs a locked master
        reference = None if req.reference is None else root / req.reference
        waiting = req.id not in locks if req.kind != "angle" else reference is not None and not reference.exists()
        if reference is not None and waiting:
            results.append(GeneratedAsset(request=req, path=target, generated=False, blocked=True))
            continue
        locked_master = req.shot == "master" and req.id in locks
        if locked_master or (target.exists() and not overwrite):
            results.append(GeneratedAsset(request=req, path=target, generated=False))
            continue
        path = backend.generate(req)
        warning = None
        if req.kind == "angle" and reference is not None:
            # a camera angle must be a real picture of the same place: re-roll the seed when it drifted
            warning = angle_problem(path, reference)
            for attempt in range(1, ANGLE_ATTEMPTS):
                if warning is None:
                    break
                path = backend.generate(req.model_copy(update={"seed": req.seed + attempt * SEED_STEP}))
                warning = angle_problem(path, reference)
        if req.sign_text is not None:
            paint_sign(path, req.sign_text, DEFAULT_FONTS)
        results.append(GeneratedAsset(request=req, path=path, generated=True, warning=warning))
        if req.kind == "model":
            composed.add(req.id)
        if req.kind == "angle":
            angled[req.id] = str(req.reference)
    for cid in sorted(composed):
        cm.compose_model_sheets(root, cid)
        cm.write_manifest(root, cid)
    for loc_id, master in sorted(angled.items()):
        sa.compose_angle_sheet(root, loc_id, master)
        sa.write_manifest(root, loc_id, master)
    return results
