"""Zero-token Wardrobe Library & Context-Aware Event Overlays (active from Episode 3+).

Allows characters to change outfits/accessories logically per scene or event without re-rendering
locked character masters and with zero LLM token cost:
1. Shared RGBA overlay library at ``assets/wardrobe/overlays/<id>.png`` (procedural defaults OR
   imported from open-source CC0 packs via ``vcu wardrobe import``).
2. Per-character bespoke 4-style wardrobe at ``assets/wardrobe/characters/<character_id>/<style>.png``
   (``formal``, ``rain``, ``work``, ``festival``) generated on CPU in < 1s with 0 VRAM.
3. Deterministic event matcher ``resolve_wardrobe_plan(script, episode)`` (inactive for ep < 3).
4. Fast CPU alpha-compositing onto locked character masters cached at
   ``assets/wardrobe/cache/<character_id>__<overlay_id>.png``.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw
from pydantic import BaseModel, Field

from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.core.models import Character, WorldBible
from vcu_studio.core.script_models import EpisodeScript

WARDROBE_DIR = "assets/wardrobe"
OVERLAYS_DIR = f"{WARDROBE_DIR}/overlays"
CHARACTERS_DIR = f"{WARDROBE_DIR}/characters"
CACHE_DIR = f"{WARDROBE_DIR}/cache"
MANIFEST_FILE = f"{WARDROBE_DIR}/manifest.json"
MIN_EPISODE = 3
OVERLAY_SIZE = (512, 512)

Anchor = Literal["head", "neck", "chest", "torso"]
VALID_ANCHORS: tuple[Anchor, ...] = ("head", "neck", "chest", "torso")

CharacterStyle = Literal["formal", "rain", "work", "festival"]
CHARACTER_STYLES: tuple[CharacterStyle, ...] = ("formal", "rain", "work", "festival")

# Normalized (x0, y0, x1, y1) placement boxes on a vertical 9:16 studio character master.
ANCHOR_BOXES: dict[Anchor, tuple[float, float, float, float]] = {
    "head": (0.26, 0.04, 0.74, 0.24),
    "neck": (0.30, 0.28, 0.70, 0.42),
    "chest": (0.34, 0.38, 0.66, 0.56),
    "torso": (0.18, 0.34, 0.82, 0.80),
}

# Faction base RGB palettes so each faction has a cohesive yet distinct visual identity.
FACTION_COLORS: dict[str, tuple[int, int, int]] = {
    "tra_da": (42, 82, 138),
    "ky_cuong": (138, 48, 62),
    "lao_dong": (46, 112, 78),
    "tien_den_bu": (166, 116, 28),
    "song_ao": (196, 72, 128),
    "nhap_cu": (86, 108, 124),
    "doanh_nhan": (34, 40, 56),
    "quan_chuc": (68, 76, 92),
    "cocc": (118, 62, 158),
    "ky_nguyen_moi": (24, 132, 148),
    "thanh_tra": (56, 60, 68),
    "tin_dung_den": (148, 38, 38),
    "the_he_moi": (38, 128, 186),
    "hong_lu": (74, 28, 36),
}
DEFAULT_FACTION_COLOR = (72, 84, 104)

EVENT_TO_STYLE: dict[str, CharacterStyle] = {
    "rain_flood": "rain",
    "tet_festival": "festival",
    "village_tour": "festival",
    "vip_formal": "formal",
    "inspection": "work",
    "worksite": "work",
    "green_carbon": "work",
    "livestream_studio": "work",
    "kitchen_market": "work",
}


class WardrobeError(Exception):
    code = "WARDROBE_ERROR"


class WardrobeEntry(BaseModel):
    id: str
    label: str
    anchor: Anchor
    path: str
    source: str = "procedural"
    license: str = "CC0-1.0"


class WardrobeManifest(BaseModel):
    overlays: dict[str, WardrobeEntry] = Field(default_factory=dict)


class WardrobePlan(BaseModel):
    episode: int
    active: bool
    event_id: str | None = None
    assignments: dict[str, str] = Field(default_factory=dict)


class EventRule(BaseModel):
    event_id: str
    overlay_id: str
    locations: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()


# Default universe wardrobe catalogue: (label, anchor, primary_rgba, accent_rgba)
DEFAULT_OVERLAYS: dict[str, tuple[str, Anchor, tuple[int, int, int, int], tuple[int, int, int, int]]] = {
    "rain_poncho": ("Áo mưa trong suốt", "torso", (66, 165, 245, 165), (255, 255, 255, 210)),
    "formal_vest": ("Áo vest & cà vạt sự kiện", "torso", (32, 42, 68, 235), (198, 40, 40, 245)),
    "hard_hat": ("Mũ bảo hộ công trường", "head", (251, 192, 45, 245), (55, 71, 79, 240)),
    "inspector_badge": ("Thẻ thanh tra / cán bộ", "chest", (198, 40, 40, 240), (255, 213, 79, 250)),
    "livestream_headset": ("Tai nghe & mic livestream", "head", (38, 50, 56, 235), (0, 229, 255, 245)),
    "chef_apron": ("Tạp dề quán cơm / chợ", "torso", (255, 243, 224, 235), (230, 81, 0, 230)),
    "eco_vest": ("Áo gile phản quang xanh", "torso", (76, 175, 80, 225), (238, 255, 65, 245)),
    "tour_badge": ("Thẻ hướng dẫn viên du lịch", "chest", (2, 136, 209, 240), (255, 255, 255, 245)),
    "tet_ao_dai": ("Áo dài lễ hội / Tết", "torso", (211, 47, 47, 235), (255, 215, 64, 245)),
    "vip_sunglasses": ("Kính râm VIP", "head", (20, 20, 25, 235), (255, 213, 79, 240)),
    "party_sash": ("Dải băng lễ hội / đại hội", "torso", (183, 28, 28, 230), (255, 238, 88, 245)),
    "winter_scarf": ("Khăn quàng cổ mùa mưa lạnh", "neck", (183, 28, 28, 240), (255, 248, 225, 235)),
}

# Deterministic zero-token context rules (checked in priority order).
EVENT_RULES: tuple[EventRule, ...] = (
    EventRule(
        event_id="rain_flood",
        overlay_id="rain_poncho",
        keywords=("mưa lũ", "ngập nước", "nước lũ", "mưa bão", "trận mưa"),
    ),
    EventRule(
        event_id="tet_festival",
        overlay_id="tet_ao_dai",
        keywords=("tết", "lễ hội", "chúc xuân"),
    ),
    EventRule(
        event_id="vip_formal",
        overlay_id="formal_vest",
        locations=(
            "phong_vip_huong_bien",
            "hoi_truong_toa_dam",
            "trung_tam_tai_chinh",
            "biet_phu_cau_vu",
            "biet_phu_hong_lu",
        ),
        keywords=("tân gia", "tọa đàm", "tiệc vip", "hội đồng quản trị", "mặc vest"),
    ),
    EventRule(
        event_id="inspection",
        overlay_id="inspector_badge",
        locations=("phong_thanh_tra_kin", "khu_hanh_chinh_do_thi", "phong_hop_tinh_gon"),
        keywords=("đoàn thanh tra", "đoàn kiểm tra", "biên bản"),
    ),
    EventRule(
        event_id="worksite",
        overlay_id="hard_hat",
        locations=("ben_cat_ven_song", "xuong_han_cu_ti"),
        keywords=("công trường", "bến cát", "máy ủi"),
    ),
    EventRule(
        event_id="green_carbon",
        overlay_id="eco_vest",
        locations=("tram_carbon_vuon_cau",),
        keywords=("tín chỉ carbon", "net zero", "chuyển đổi xanh"),
    ),
    EventRule(
        event_id="livestream_studio",
        overlay_id="livestream_headset",
        locations=("kho_livestream_be_na", "dai_loa_phuong"),
        keywords=("livestream", "trường quay"),
    ),
    EventRule(
        event_id="kitchen_market",
        overlay_id="chef_apron",
        locations=("quan_com_chi_bay", "cho_sang_huong_tra"),
    ),
    EventRule(
        event_id="village_tour",
        overlay_id="tour_badge",
        keywords=("hướng dẫn viên", "check-in", "du lịch sinh thái"),
    ),
)


def overlay_path(overlay_id: str) -> str:
    return f"{OVERLAYS_DIR}/{overlay_id}.png"


def character_overlay_id(character_id: str, style: CharacterStyle) -> str:
    return f"char_{character_id}_{style}"


def character_overlay_path(character_id: str, style: CharacterStyle) -> str:
    return f"{CHARACTERS_DIR}/{character_id}/{style}.png"


def cache_path(character_id: str, overlay_id: str) -> str:
    return f"{CACHE_DIR}/{character_id}__{overlay_id}.png"


def load_manifest(root: Path) -> WardrobeManifest:
    path = root / MANIFEST_FILE
    if not path.exists():
        return WardrobeManifest()
    return WardrobeManifest.model_validate_json(path.read_text(encoding="utf-8"))


def _save_manifest(root: Path, manifest: WardrobeManifest) -> None:
    atomic_write_text(root / MANIFEST_FILE, manifest.model_dump_json(indent=2) + "\n")


def _draw_default_overlay(
    anchor: Anchor,
    primary: tuple[int, int, int, int],
    accent: tuple[int, int, int, int],
) -> Image.Image:
    w, h = OVERLAY_SIZE
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if anchor == "head":
        d.chord([48, 80, w - 48, h - 80], start=180, end=360, fill=primary, outline=accent, width=10)
        d.rounded_rectangle([32, h // 2 - 12, w - 32, h // 2 + 36], radius=16, fill=accent)
    elif anchor == "neck":
        d.rounded_rectangle([64, 140, w - 64, 300], radius=48, fill=primary, outline=accent, width=8)
        d.rounded_rectangle([w // 2 - 36, 260, w // 2 + 36, h - 48], radius=20, fill=accent)
    elif anchor == "chest":
        d.rounded_rectangle([128, 120, w - 128, h - 100], radius=24, fill=primary, outline=accent, width=10)
        d.line([(w // 2 - 40, 24), (w // 2, 120), (w // 2 + 40, 24)], fill=accent, width=12)
        d.rounded_rectangle([168, 200, w - 168, 250], radius=10, fill=accent)
    else:  # torso
        d.polygon([(120, 48), (w - 120, 48), (w - 48, h - 40), (48, h - 40)], fill=primary, outline=accent)
        d.polygon([(w // 2 - 44, 48), (w // 2 + 44, 48), (w // 2, 240)], fill=accent)
    return img


def _character_palette(character: Character) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    base = FACTION_COLORS.get(character.faction, DEFAULT_FACTION_COLOR)
    digest = hashlib.sha256(character.id.encode("utf-8")).digest()
    shift = [(digest[i] % 37) - 18 for i in range(3)]
    primary = (
        max(24, min(230, base[0] + shift[0])),
        max(24, min(230, base[1] + shift[1])),
        max(24, min(230, base[2] + shift[2])),
    )
    accent = (
        max(60, min(250, 255 - primary[0] // 2)),
        max(60, min(250, 200 + (digest[3] % 50))),
        max(40, min(230, 80 + (digest[4] % 120))),
    )
    return primary, accent


def _draw_character_outfit(character: Character, style: CharacterStyle) -> Image.Image:
    w, h = OVERLAY_SIZE
    primary_rgb, accent_rgb = _character_palette(character)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if style == "formal":
        coat = (*primary_rgb, 238)
        lapel = (max(12, primary_rgb[0] - 28), max(12, primary_rgb[1] - 28), max(12, primary_rgb[2] - 28), 245)
        tie = (*accent_rgb, 248)
        d.polygon([(112, 44), (w - 112, 44), (w - 44, h - 36), (44, h - 36)], fill=coat, outline=lapel)
        d.polygon([(w // 2 - 58, 44), (w // 2 + 58, 44), (w // 2, 250)], fill=(246, 246, 248, 245))
        d.polygon(
            [(w // 2 - 18, 56), (w // 2 + 18, 56), (w // 2 + 24, 240), (w // 2, 278), (w // 2 - 24, 240)], fill=tie
        )
        d.rounded_rectangle([w - 165, 175, w - 105, 195], radius=6, fill=tie)
    elif style == "rain":
        poncho = (primary_rgb[0] // 2 + 64, primary_rgb[1] // 2 + 96, min(255, primary_rgb[2] // 2 + 128), 165)
        trim = (*accent_rgb, 230)
        d.polygon([(96, 36), (w - 96, 36), (w - 28, h - 32), (28, h - 32)], fill=poncho, outline=trim)
        d.line([(w // 2, 36), (w // 2, h - 32)], fill=trim, width=10)
        d.rounded_rectangle([72, h - 120, w - 72, h - 96], radius=8, fill=(255, 255, 255, 210))
    elif style == "work":
        vest = (*primary_rgb, 232)
        stripe = (238, 255, 65, 240)
        pocket = (*accent_rgb, 235)
        d.polygon([(118, 48), (w - 118, 48), (w - 56, h - 40), (56, h - 40)], fill=vest, outline=pocket)
        d.rectangle([72, 260, w - 72, 294], fill=stripe)
        d.rectangle([72, 336, w - 72, 368], fill=stripe)
        d.rounded_rectangle([128, 146, 216, 210], radius=10, fill=pocket)
    else:  # festival
        robe = (
            min(235, primary_rgb[0] // 2 + 120),
            max(24, primary_rgb[1] // 3 + 20),
            max(24, primary_rgb[2] // 3 + 24),
            238,
        )
        gold = (255, 215, 64, 248)
        d.polygon([(116, 44), (w - 116, 44), (w - 48, h - 32), (48, h - 32)], fill=robe, outline=gold)
        d.line([(w // 2 - 48, 48), (w // 2 + 48, 128), (w // 2 + 48, h - 36)], fill=gold, width=10)
        d.ellipse([w // 2 - 42, 168, w // 2 + 42, 252], outline=gold, width=8)
    return img


def init_wardrobe_library(root: Path, overwrite: bool = False) -> list[Path]:
    """Generate the shared default RGBA wardrobe overlays + manifest (0 GPU, 0 tokens)."""
    manifest = load_manifest(root)
    created: list[Path] = []
    for oid, (label, anchor, primary, accent) in DEFAULT_OVERLAYS.items():
        rel = overlay_path(oid)
        target = root / rel
        if oid not in manifest.overlays:
            manifest.overlays[oid] = WardrobeEntry(id=oid, label=label, anchor=anchor, path=rel)
        if target.exists() and not overwrite:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        _draw_default_overlay(anchor, primary, accent).save(target)
        created.append(target)
    _save_manifest(root, manifest)
    return created


def init_character_wardrobes(root: Path, bible: WorldBible, overwrite: bool = False) -> list[Path]:
    """Generate 4 bespoke CPU RGBA outfits per character in the WorldBible (0 GPU, 0 tokens)."""
    manifest = load_manifest(root)
    created: list[Path] = []
    style_labels: dict[CharacterStyle, str] = {
        "formal": "Trang phục sự kiện / VIP",
        "rain": "Áo mưa chống lũ",
        "work": "Đồ lao động / công vụ",
        "festival": "Trang phục lễ hội / Tết",
    }
    for char in bible.characters:
        for style in CHARACTER_STYLES:
            oid = character_overlay_id(char.id, style)
            rel = character_overlay_path(char.id, style)
            target = root / rel
            if oid not in manifest.overlays:
                manifest.overlays[oid] = WardrobeEntry(
                    id=oid,
                    label=f"{char.name} — {style_labels[style]}",
                    anchor="torso",
                    path=rel,
                )
            if target.exists() and not overwrite:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            _draw_character_outfit(char, style).save(target)
            created.append(target)
    _save_manifest(root, manifest)
    return created


def import_overlay(
    root: Path,
    overlay_id: str,
    source_image: Path,
    anchor: str = "torso",
    source: str = "local",
    license_name: str = "CC0-1.0",
) -> WardrobeEntry:
    """Import an open-source/external PNG into assets/wardrobe/overlays/ as standardized RGBA."""
    if not source_image.exists():
        raise WardrobeError(f"source overlay image missing: {source_image}")
    if anchor not in VALID_ANCHORS:
        raise WardrobeError(f"invalid anchor '{anchor}' (use {'|'.join(VALID_ANCHORS)})")
    rel = overlay_path(overlay_id)
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(source_image) as img:
        img.convert("RGBA").save(target)
    manifest = load_manifest(root)
    entry = WardrobeEntry(
        id=overlay_id,
        label=overlay_id.replace("_", " ").title(),
        anchor=anchor,
        path=rel,
        source=source,
        license=license_name,
    )
    manifest.overlays[overlay_id] = entry
    _save_manifest(root, manifest)
    return entry


def _matches(text: str, keyword: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(keyword)}(?!\w)", text) is not None


def _detect_event(script: EpisodeScript) -> EventRule | None:
    haystack = f"{script.title} {script.topic} {script.summary}".lower()
    for rule in EVENT_RULES:
        if script.location_id in rule.locations or any(_matches(haystack, kw) for kw in rule.keywords):
            return rule
    return None


def resolve_overlay_file(root: Path, overlay_id: str, manifest: WardrobeManifest | None = None) -> Path:
    m = manifest if manifest is not None else load_manifest(root)
    if overlay_id in m.overlays:
        return root / m.overlays[overlay_id].path
    return root / overlay_path(overlay_id)


def rendered_outfits(root: Path, cast: list[str]) -> dict[str, str]:
    """Real outfit pictures (`scripts/render_outfits.py`: the locked master re-dressed): overlay id -> path."""
    found: dict[str, str] = {}
    for cid in cast:
        for picture in sorted((root / "assets" / "wardrobe" / "outfits" / cid).glob("*.png")):
            found[f"char_{cid}_{picture.stem}"] = picture.relative_to(root).as_posix()
    return found


def resolve_wardrobe_plan(
    script: EpisodeScript, episode: int, manifest: WardrobeManifest | None = None, rendered: set[str] | None = None
) -> WardrobePlan:
    """Resolve per-character overlay assignments with 0 LLM tokens; inactive before Episode 3."""
    if episode < MIN_EPISODE:
        return WardrobePlan(episode=episode, active=False)
    manifest_ids = (set(manifest.overlays) if manifest else set()) | (rendered or set())
    known = set(DEFAULT_OVERLAYS) | manifest_ids
    rule = _detect_event(script)
    assignments: dict[str, str] = {}
    if rule:
        style = EVENT_TO_STYLE[rule.event_id]
        for cid in script.characters:
            bespoke = character_overlay_id(cid, style)
            assignments[cid] = bespoke if bespoke in manifest_ids else rule.overlay_id
    for cid, oid in script.wardrobe_overrides.items():
        if cid not in script.characters:
            continue
        if oid == "none":
            assignments.pop(cid, None)
        elif oid in known:
            assignments[cid] = oid
    return WardrobePlan(
        episode=episode,
        active=True,
        event_id=rule.event_id if rule else None,
        assignments=assignments,
    )


def compose_character_overlay(root: Path, character_id: str, overlay_id: str) -> Path:
    """Alpha-composite a wardrobe overlay PNG onto a character master, caching the RGB result."""
    master = root / f"assets/characters/{character_id}/model/master.png"
    if not master.exists():
        raise WardrobeError(f"character master missing: {master}")
    manifest = load_manifest(root)
    overlay = resolve_overlay_file(root, overlay_id, manifest)
    if not overlay.exists():
        raise WardrobeError(f"wardrobe overlay missing: {overlay}")
    out = root / cache_path(character_id, overlay_id)
    if out.exists() and out.stat().st_mtime >= max(master.stat().st_mtime, overlay.stat().st_mtime):
        return out
    anchor: Anchor = manifest.overlays[overlay_id].anchor if overlay_id in manifest.overlays else "torso"
    x0, y0, x1, y1 = ANCHOR_BOXES[anchor]
    with Image.open(master) as base_img, Image.open(overlay) as ov_img:
        base = base_img.convert("RGBA")
        bw, bh = base.size
        box_w, box_h = max(1, round((x1 - x0) * bw)), max(1, round((y1 - y0) * bh))
        resized = ov_img.convert("RGBA").resize((box_w, box_h), Image.Resampling.LANCZOS)
        base.alpha_composite(resized, (round(x0 * bw), round(y0 * bh)))
        out.parent.mkdir(parents=True, exist_ok=True)
        base.convert("RGB").save(out)
    return out
