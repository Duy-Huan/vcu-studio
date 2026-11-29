"""Procedural flat illustrations of the Vườn Cừa cast and locations (stand-in until ComfyUI renders)."""

from __future__ import annotations

import math
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from vcu_studio.engines.character_model import EXPRESSIONS
from vcu_studio.engines.image_gen import DEFAULT_FONTS, ImageRequest

W, H, S = 1080, 1920, 2
Color = tuple[int, int, int]


def rgb(h: str) -> Color:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


class Canvas:
    """Supersampled drawing surface (coordinates in 1080x1920 space)."""

    def __init__(self) -> None:
        self.img = Image.new("RGB", (W * S, H * S), "white")
        self.d = ImageDraw.Draw(self.img)

    def _s(self, pts: list[float]) -> list[float]:
        return [p * S for p in pts]

    def ell(self, x1: float, y1: float, x2: float, y2: float, fill: Color, outline: Color | None = None) -> Canvas:
        self.d.ellipse(self._s([x1, y1, x2, y2]), fill=fill, outline=outline, width=3 * S if outline else 0)
        return self

    def rect(self, x1: float, y1: float, x2: float, y2: float, fill: Color, r: float = 0) -> Canvas:
        self.d.rounded_rectangle(self._s([x1, y1, x2, y2]), radius=r * S, fill=fill)
        return self

    def poly(self, pts: list[tuple[float, float]], fill: Color) -> Canvas:
        self.d.polygon([(x * S, y * S) for x, y in pts], fill=fill)
        return self

    def line(self, pts: list[tuple[float, float]], fill: Color, width: float) -> Canvas:
        self.d.line([(x * S, y * S) for x, y in pts], fill=fill, width=int(width * S), joint="curve")
        return self

    def arc(self, box: list[float], start: float, end: float, fill: Color, width: float) -> Canvas:
        self.d.arc(self._s(box), start, end, fill=fill, width=int(width * S))
        return self

    def gradient(self, top: Color, bottom: Color, y1: float, y2: float) -> None:
        for y in range(int(y1), int(y2)):
            k = (y - y1) / (y2 - y1)
            self.line([(0, y), (W, y)], tuple(int(a + (b - a) * k) for a, b in zip(top, bottom, strict=True)), 1.6)  # type: ignore[arg-type]

    def done(self) -> Image.Image:
        return self.img.resize((W, H), Image.Resampling.LANCZOS)


# --------------------------------------------------------------------- characters
@dataclass(frozen=True)
class Spec:
    fur: str
    ears: str  # pointy | floppy
    outfit: str
    bottom: str
    pattern: str = "none"  # none | tabby | calico | mask | husky | pug
    hair: str = "none"  # none | part | bowl | slick | ponytail
    hair_color: str = "#1c1c1c"
    accessories: list[str] = field(default_factory=list)


SPECS: dict[str, Spec] = {
    "cau_vang": Spec("#d9a35f", "pointy", "#f4f4f0", "#1f3a6e", hair="part", accessories=["stool"]),
    "meo_muop": Spec("#e8883a", "pointy", "#6b7a3a", "#cdbf9a", "tabby", "bowl", accessories=["seeds"]),
    "ba_tam": Spec("#e0a050", "pointy", "#f3b5c8", "#f3b5c8", "husky", accessories=["apron", "ledger"]),
    "bac_truong_thon": Spec("#c9a77c", "floppy", "#d8c9a6", "#6e7078", "pug", accessories=["glasses", "megaphone"]),
    "anh_ba_shiper": Spec("#9aa3ad", "pointy", "#3b8a4f", "#2c3e50", "husky", accessories=["helmet", "parcel"]),
    "den_dat_dai": Spec("#2b2b2b", "floppy", "#b3262b", "#2c2c34", hair="slick", accessories=["chain", "shades"]),
    "cu_ti": Spec("#d9b25f", "floppy", "#2f5d9e", "#2f5d9e", accessories=["scarf", "soot"]),
    "thay_giao_hung": Spec("#efe3cf", "pointy", "#fafafa", "#6b6e7a", "mask", accessories=["glasses", "laptop"]),
    "be_na": Spec("#f4f4f4", "pointy", "#e8749a", "#e8749a", accessories=["bunny", "ringlight"]),
    "chi_dau": Spec("#f4eee4", "pointy", "#7fb4e0", "#4a5568", "calico", "ponytail", accessories=["bag"]),
}
DEFAULT_SPEC = Spec("#c8a878", "pointy", "#888888", "#555555")


def _shade(c: Color, k: float) -> Color:
    return int(c[0] * k), int(c[1] * k), int(c[2] * k)


def _ears(c: Canvas, spec: Spec, cx: float, hy: float, k: float) -> None:
    fur, inner = rgb(spec.fur), _shade(rgb(spec.fur), 0.7)
    if spec.ears == "pointy":
        for sx in (-1, 1):
            c.poly(
                [(cx + sx * 60 * k, hy - 150 * k), (cx + sx * 190 * k, hy - 330 * k), (cx + sx * 215 * k, hy - 90 * k)],
                fur,
            )
            c.poly(
                [
                    (cx + sx * 100 * k, hy - 150 * k),
                    (cx + sx * 180 * k, hy - 270 * k),
                    (cx + sx * 190 * k, hy - 120 * k),
                ],
                inner,
            )
    else:
        for sx in (-1, 1):
            c.ell(cx + sx * 215 * k - 70 * k, hy - 150 * k, cx + sx * 215 * k + 70 * k, hy + 120 * k, _shade(fur, 0.6))


def _pattern(c: Canvas, spec: Spec, cx: float, hy: float, k: float) -> None:
    fur = rgb(spec.fur)
    dark = _shade(fur, 0.55)
    kinds: dict[str, Callable[[], object]] = {
        "none": lambda: None,
        "tabby": lambda: [
            c.line([(cx + dx * k, hy - 200 * k), (cx + dx * k, hy - 130 * k)], dark, 14 * k) for dx in (-40, 0, 40)
        ],
        "calico": lambda: [
            c.ell(cx + dx * k - 60 * k, hy - 190 * k, cx + dx * k + 60 * k, hy - 80 * k, col)
            for dx, col in ((-110, rgb("#e08a3c")), (120, rgb("#2b2b2b")))
        ],
        "mask": lambda: c.ell(cx - 110 * k, hy - 20 * k, cx + 110 * k, hy + 170 * k, rgb("#6b4a3a")),
        "husky": lambda: c.ell(cx - 150 * k, hy - 10 * k, cx + 150 * k, hy + 190 * k, rgb("#f6f6f6")),
        "pug": lambda: c.ell(cx - 120 * k, hy - 10 * k, cx + 120 * k, hy + 190 * k, rgb("#3a2f2a")),
    }
    kinds[spec.pattern]()


def _hair(c: Canvas, spec: Spec, cx: float, hy: float, k: float) -> None:
    col = rgb(spec.hair_color)
    kinds: dict[str, Callable[[], object]] = {
        "none": lambda: None,
        "part": lambda: c.poly(
            [
                (cx - 190 * k, hy - 80 * k),
                (cx, hy - 250 * k),
                (cx + 190 * k, hy - 80 * k),
                (cx + 120 * k, hy - 150 * k),
                (cx, hy - 130 * k),
                (cx - 120 * k, hy - 150 * k),
            ],
            col,
        ),
        "bowl": lambda: c.rect(cx - 200 * k, hy - 230 * k, cx + 200 * k, hy - 90 * k, col, 90 * k),
        "slick": lambda: (
            c.rect(cx - 190 * k, hy - 240 * k, cx + 190 * k, hy - 100 * k, col, 100 * k),
            c.line([(cx - 100 * k, hy - 200 * k), (cx + 60 * k, hy - 215 * k)], (120, 120, 130), 10 * k),
        ),
        "ponytail": lambda: (
            c.rect(cx - 190 * k, hy - 240 * k, cx + 190 * k, hy - 110 * k, col, 90 * k),
            c.ell(cx + 150 * k, hy - 220 * k, cx + 290 * k, hy + 20 * k, col),
        ),
    }
    kinds[spec.hair]()


def _acc(c: Canvas, name: str, cx: float, hy: float, k: float) -> None:
    body_y = hy + 170 * k
    ink = (30, 30, 30)
    items: dict[str, Callable[[], object]] = {
        "stool": lambda: c.rect(cx - 150 * k, hy + 860 * k, cx + 150 * k, hy + 900 * k, rgb("#c0262d"), 12 * k),
        "seeds": lambda: c.ell(cx + 150 * k, hy + 560 * k, cx + 250 * k, hy + 610 * k, rgb("#8a6a3a")),
        "apron": lambda: c.rect(cx - 120 * k, body_y + 130 * k, cx + 120 * k, body_y + 520 * k, rgb("#ffffff"), 30 * k),
        "ledger": lambda: (
            c.rect(cx + 120 * k, body_y + 250 * k, cx + 290 * k, body_y + 420 * k, rgb("#7a4a2a"), 10 * k),
            c.line([(cx + 140 * k, body_y + 290 * k), (cx + 270 * k, body_y + 290 * k)], (240, 230, 200), 8 * k),
        ),
        "glasses": lambda: (
            c.ell(cx - 120 * k, hy - 70 * k, cx - 20 * k, hy + 30 * k, (255, 255, 255), ink),
            c.ell(cx + 20 * k, hy - 70 * k, cx + 120 * k, hy + 30 * k, (255, 255, 255), ink),
        ),
        "megaphone": lambda: c.poly(
            [
                (cx + 150 * k, body_y + 200 * k),
                (cx + 330 * k, body_y + 120 * k),
                (cx + 330 * k, body_y + 300 * k),
                (cx + 150 * k, body_y + 260 * k),
            ],
            rgb("#c9c9c9"),
        ),
        "helmet": lambda: c.rect(cx - 215 * k, hy - 270 * k, cx + 215 * k, hy - 60 * k, rgb("#4fa86a"), 140 * k),
        "parcel": lambda: c.rect(cx - 260 * k, body_y + 60 * k, cx - 120 * k, body_y + 320 * k, rgb("#b98a55"), 16 * k),
        "chain": lambda: c.arc(
            [cx - 110 * k, body_y - 30 * k, cx + 110 * k, body_y + 150 * k], 0, 180, rgb("#e6c23a"), 14 * k
        ),
        "shades": lambda: c.rect(cx - 150 * k, hy - 60 * k, cx + 150 * k, hy + 10 * k, (15, 15, 20), 30 * k),
        "scarf": lambda: c.rect(cx - 150 * k, body_y - 40 * k, cx + 150 * k, body_y + 40 * k, rgb("#c4423a"), 30 * k),
        "soot": lambda: c.ell(cx + 60 * k, hy + 20 * k, cx + 130 * k, hy + 70 * k, (60, 60, 60)),
        "laptop": lambda: c.rect(
            cx - 160 * k, body_y + 300 * k, cx + 160 * k, body_y + 440 * k, rgb("#9aa3ad"), 14 * k
        ),
        "bunny": lambda: [
            c.rect(cx + dx * k - 30 * k, hy - 470 * k, cx + dx * k + 30 * k, hy - 200 * k, rgb("#f6a3c0"), 30 * k)
            for dx in (-90, 90)
        ],
        "ringlight": lambda: (
            c.ell(cx + 150 * k, body_y + 80 * k, cx + 330 * k, body_y + 260 * k, (255, 255, 255), rgb("#ffd54a")),
            c.rect(cx + 225 * k, body_y + 260 * k, cx + 255 * k, body_y + 520 * k, (60, 60, 60), 8 * k),
        ),
        "bag": lambda: (
            c.line([(cx - 150 * k, body_y), (cx + 110 * k, body_y + 420 * k)], rgb("#8a6a3a"), 22 * k),
            c.rect(cx + 40 * k, body_y + 360 * k, cx + 200 * k, body_y + 500 * k, rgb("#8a6a3a"), 18 * k),
        ),
    }
    items[name]()


def draw_character(c: Canvas, spec: Spec, cx: float, hy: float, k: float, mood: int = 0) -> None:
    fur, outfit, bottom = rgb(spec.fur), rgb(spec.outfit), rgb(spec.bottom)
    c.rect(cx - 150 * k, hy + 560 * k, cx - 40 * k, hy + 860 * k, fur, 40 * k)
    c.rect(cx + 40 * k, hy + 560 * k, cx + 150 * k, hy + 860 * k, fur, 40 * k)
    c.rect(cx - 165 * k, hy + 520 * k, cx + 165 * k, hy + 700 * k, bottom, 40 * k)
    c.rect(cx - 215 * k, hy + 180 * k, cx - 150 * k, hy + 560 * k, fur, 30 * k)
    c.rect(cx + 150 * k, hy + 180 * k, cx + 215 * k, hy + 560 * k, fur, 30 * k)
    c.rect(cx - 185 * k, hy + 170 * k, cx + 185 * k, hy + 620 * k, outfit, 60 * k)
    _ears(c, spec, cx, hy, k)
    c.ell(cx - 215 * k, hy - 215 * k, cx + 215 * k, hy + 215 * k, fur)
    _pattern(c, spec, cx, hy, k)
    _hair(c, spec, cx, hy, k)
    c.ell(
        cx - 105 * k,
        hy + 20 * k,
        cx + 105 * k,
        hy + 170 * k,
        _shade(fur, 1.12) if spec.pattern == "none" else rgb("#f3e7d6"),
    )
    c.ell(cx - 34 * k, hy + 40 * k, cx + 34 * k, hy + 85 * k, (35, 25, 25))
    for sx in (-1, 1):
        ex = cx + sx * 85 * k
        c.ell(ex - 38 * k, hy - 60 * k, ex + 38 * k, hy + 12 * k, (255, 255, 255))
        c.ell(ex - 17 * k + mood % 3 * 4 * k, hy - 45 * k, ex + 17 * k + mood % 3 * 4 * k, hy - 5 * k, (20, 20, 20))
        c.line(
            [
                (ex - 40 * k, hy - 90 * k + sx * mood % 2 * 14 * k),
                (ex + 40 * k, hy - 80 * k - sx * (mood // 2 % 2) * 14 * k),
            ],
            (40, 30, 25),
            10 * k,
        )
    mouth = [(0, 215), (180, 360), (200, 340), (20, 160)][mood % 4]
    c.arc(
        [cx - 70 * k, hy + 70 * k, cx + 70 * k, hy + 150 * k + mouth[0] * k * 0.1],
        mouth[0] and 0 or 10,
        170 if mood % 4 != 3 else 350,
        (60, 30, 30),
        8 * k,
    )
    for name in spec.accessories:
        _acc(c, name, cx, hy, k)


# ---------------------------------------------------------------------- scenes
def _sky(c: Canvas, top: str, bottom: str) -> None:
    c.gradient(rgb(top), rgb(bottom), 0, 1150)
    c.ell(700, 140, 960, 400, rgb("#fff2b0"))


def _hedge(c: Canvas, y: float, h: float) -> None:
    for i in range(0, 12):
        c.rect(i * 92 - 10, y, i * 92 + 90, y + h, rgb("#2f7d3a" if i % 2 else "#3a8f45"), 22)


def _house(c: Canvas, x: float, y: float, w: float) -> None:
    c.rect(x, y + 120, x + w, y + 360, rgb("#e2b84e"))
    c.poly([(x - 30, y + 130), (x + w / 2, y - 40), (x + w + 30, y + 130)], rgb("#8a5a3a"))
    for r in range(5):
        c.line([(x - 10 + r * 14, y + 110 - r * 26), (x + w + 10 - r * 14, y + 110 - r * 26)], rgb("#6e4528"), 6)
    c.rect(x + w / 2 - 60, y + 200, x + w / 2 + 60, y + 360, rgb("#5a3a22"))


def _bamboo(c: Canvas, xs: list[int]) -> None:
    for x in xs:
        c.rect(x, 300, x + 22, 1250, rgb("#6faa4a"), 10)
        for y in range(380, 1250, 170):
            c.rect(x - 4, y, x + 26, y + 12, rgb("#4e8a34"), 6)


def _ground(c: Canvas, color: str) -> None:
    c.rect(0, 1180, W, H, rgb(color))
    c.poly([(380, 1180), (700, 1180), (1000, H), (60, H)], rgb("#cdb892"))


def _stall(c: Canvas) -> None:
    c.rect(300, 1330, 780, 1370, rgb("#b8bcc2"), 10)
    for x in (330, 700):
        c.rect(x, 1370, x + 20, 1560, (120, 120, 120), 6)
    for x in (260, 760):
        c.rect(x, 1450, x + 110, 1500, rgb("#c0262d"), 14)
        c.rect(x + 45, 1500, x + 65, 1620, (110, 110, 110), 6)
    c.ell(420, 1270, 540, 1335, rgb("#cfd3d8"))


def _grocery(c: Canvas) -> None:
    c.rect(180, 1160, 900, 1560, rgb("#8a5a3a"), 18)
    for i in range(10):
        c.rect(220 + i * 66, 1200, 250 + i * 66, 1330, [rgb("#e84a4a"), rgb("#f2c230"), rgb("#4aa0e8")][i % 3], 6)
    c.rect(300, 1460, 780, 1500, rgb("#6e4528"), 8)
    c.rect(520, 1420, 640, 1460, rgb("#f3e9c8"), 4)


def _gate(c: Canvas) -> None:
    for x in (150, 810):
        c.rect(x, 700, x + 120, 1560, rgb("#a65a3a"), 14)
    c.rect(130, 660, 1010, 740, rgb("#8a3f28"), 14)
    c.poly([(800, 560), (900, 520), (900, 640), (800, 620)], rgb("#b8bcc2"))
    c.rect(180, 1180, 330, 1360, rgb("#d9b77a"), 8)


def _studio(c: Canvas) -> None:
    for i, (x, y) in enumerate(((140, 1360), (320, 1420), (720, 1380), (880, 1440))):
        c.rect(x, y, x + 150, y + 130, rgb("#b98a55" if i % 2 else "#a97a45"), 8)
    c.ell(700, 800, 900, 1000, (255, 255, 255), rgb("#ffd54a"))
    c.rect(790, 1000, 810, 1380, (60, 60, 60), 6)
    c.rect(0, 0, 160, H, rgb("#f6b6cc"))


def _workshop(c: Canvas) -> None:
    c.rect(100, 1280, 600, 1300, rgb("#9aa3ad"), 4)
    c.rect(140, 1300, 560, 1540, rgb("#6b6e7a"), 10)
    for dx, dy in ((560, 1250), (590, 1230), (620, 1260), (540, 1220)):
        c.ell(dx, dy, dx + 18, dy + 18, rgb("#ffcf40"))
    for i in range(4):
        c.line([(700 + i * 90, 1560), (700 + i * 90, 1250)], rgb("#8a5a3a"), 10)
    c.line([(700, 1280), (1000, 1280)], rgb("#8a5a3a"), 10)


def _dike(c: Canvas) -> None:
    c.gradient(rgb("#2a4a6a"), rgb("#e88a3a"), 1000, 1250)
    for x in (140, 360, 620, 860):
        c.rect(x, 1400, x + 34, 1560, (245, 245, 245), 4)
        c.rect(x, 1400, x + 34, 1440, rgb("#d33a2a"), 4)
    c.rect(300, 1580, 780, 1680, rgb("#e8d9a8"), 8)


@dataclass(frozen=True)
class SceneSpec:
    sky: tuple[str, str]
    ground: str
    props: Callable[[Canvas], None]
    house: bool = True
    bamboo: bool = True


SCENES: dict[str, SceneSpec] = {
    "quan_tra_da_dau_ngo": SceneSpec(("#bfe3d0", "#fbe7a8"), "#9bbf6a", _stall),
    "tap_hoa_ba_tam": SceneSpec(("#f6d6a0", "#fbe7c0"), "#a5c36a", _grocery),
    "cong_lang_bang_tin": SceneSpec(("#bfe0d8", "#f3e3a0"), "#8fb862", _gate, house=False),
    "kho_livestream_be_na": SceneSpec(("#f3c6d8", "#fbe0e8"), "#d9b88a", _studio, house=False, bamboo=False),
    "xuong_han_cu_ti": SceneSpec(("#f6d49a", "#fbe3b0"), "#a58a5a", _workshop),
    "vuon_rau_thay_hung": SceneSpec(("#cfe8b0", "#f8f0b8"), "#7cb050", _workshop),
    "bai_dat_quy_hoach_bo_de": SceneSpec(("#6a5a9a", "#f0a050"), "#8aa850", _dike, house=False),
    "quan_nhau_ven_song": SceneSpec(("#2a3a6a", "#f08a5a"), "#8a9a6a", _stall),
    "quan_karaoke_xom": SceneSpec(("#5a2a8a", "#e04ab0"), "#6a4a7a", _studio, house=False, bamboo=False),
    "ben_song_tam_ky": SceneSpec(("#8ac0e0", "#f6d08a"), "#6a9ab0", _dike, house=False),
    "cho_sang_huong_tra": SceneSpec(("#f8e0c0", "#fff0d0"), "#b0a070", _grocery),
    "quan_cafe_vong": SceneSpec(("#b0e0c0", "#f0f0b0"), "#7aa860", _stall),
    "quan_mi_quang_com_ga": SceneSpec(("#ffe0a0", "#fff8d8"), "#c0a060", _grocery),
    "san_dinh_lang": SceneSpec(("#a0c8f0", "#f8e8b0"), "#b07a5a", _gate, house=False),
}
DEFAULT_SCENE = SceneSpec(("#cfe3d8", "#f3e6b0"), "#9bbf6a", _stall)


def draw_scene(c: Canvas, spec: SceneSpec) -> None:
    _sky(c, *spec.sky)
    if spec.bamboo:
        _bamboo(c, [40, 90, 960, 1010])
    if spec.house:
        _house(c, 330, 700, 420)
    _hedge(c, 1060, 150)
    _ground(c, spec.ground)
    spec.props(c)


# ---------------------------------------------------------------------- backend
class IllustratedBackend:
    name = "illustrated"

    def __init__(self, root: Path, font_candidates: list[str] | None = None) -> None:
        self.root = root
        self.fonts = DEFAULT_FONTS if font_candidates is None else font_candidates

    def _font(self, size: int) -> Any:
        for p in self.fonts:
            if Path(p).exists():
                try:
                    return ImageFont.truetype(p, size)
                except OSError:
                    continue
        return ImageFont.load_default(size)

    def _banner(self, img: Image.Image, title: str, subtitle: str) -> None:
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([60, H - 250, W - 60, H - 70], radius=40, fill=(30, 50, 35))
        size = 78
        while size > 30 and d.textlength(title, font=self._font(size)) > W - 160:
            size -= 4
        d.text((W // 2, H - 195), title, fill=(255, 255, 255), font=self._font(size), anchor="mm")
        d.text((W // 2, H - 120), subtitle, fill=(255, 214, 120), font=self._font(36), anchor="mm")

    def _hero(self, c: Canvas, spec: Spec) -> None:
        c.gradient(rgb("#cfe8d6"), rgb("#f6e7b4"), 0, 1300)
        _hedge(c, 1000, 160)
        c.rect(0, 1160, W, H, rgb("#9bbf6a"))
        draw_character(c, spec, 540, 620, 1.0)

    def _studio(self, c: Canvas, spec: Spec, mood: int = 0) -> None:
        """Model-sheet part (master, angle, expression): one character on a grey studio backdrop."""
        c.gradient(rgb("#d8d8d8"), rgb("#f2f2f2"), 0, H)
        draw_character(c, spec, 540, 620, 1.0, mood=mood)

    def generate(self, request: ImageRequest) -> Path:
        c = Canvas()
        if request.kind in ("scene", "angle"):
            draw_scene(c, SCENES.get(request.id, DEFAULT_SCENE))
            subtitle = "Làng Vườn Cừa"
        else:
            spec = SPECS.get(request.id, DEFAULT_SPEC)
            if request.shot == "hero" or request.kind == "keyframe":
                self._hero(c, spec)
            else:
                moods = list(EXPRESSIONS)
                expr = request.shot.removeprefix("expr_")
                self._studio(c, spec, mood=moods.index(expr) if expr in moods else 0)
            subtitle = request.shot
        img = c.done()
        self._banner(img, request.title, subtitle)
        out = self.root / request.out_path
        out.parent.mkdir(parents=True, exist_ok=True)
        img.save(out)
        return out


_ = (math, zlib)
