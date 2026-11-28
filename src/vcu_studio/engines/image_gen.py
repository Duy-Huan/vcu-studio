"""Reference-image engine for the Vườn Cừa cast and locations (pluggable backends)."""

from __future__ import annotations

import io
import json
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
from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.core.models import WorldBible

STYLE_PREFIX = (
    "photorealistic cinematic still, anthropomorphic animal characters living in the Vietnamese "
    "peri-urban village 'Vườn Cừa', warm natural light, shallow depth of field, 9:16 vertical, "
    "consistent character design"
)
NEGATIVE = "text, watermark, logo, deformed, extra limbs, blurry, low quality, human face, cartoon, 3d render"

SCENE_PROMPTS: dict[str, str] = {
    "quan_tra_da_dau_ngo": "Vietnamese sidewalk iced-tea stall at the village alley entrance, low stainless steel table, "
    "red and blue plastic stools, aluminum tea kettle, plate of sunflower seeds, mossy single-storey house wall, shady tree",
    "tap_hoa_ba_tam": "traditional Vietnamese village grocery store at a three-way junction, snack strings and shampoo "
    "sachets hanging, instant noodle boxes, wooden counter with a thick handwritten debt ledger",
    "cong_lang_bang_tin": "old brick village gate with a loudspeaker on a pole and a notice board pinned with planning "
    "and meeting announcements, Vietnamese countryside road",
    "kho_livestream_be_na": "converted storage room full of shipping cartons, bright ring-light livestream setup, "
    "pink curtain backdrop, clothes racks and cosmetics",
    "xuong_han_cu_ti": "small rural welding workshop with sparks, steel frames, oil-stained floor, warm afternoon light",
    "vuon_rau_thay_hung": "tidy hydroponic vegetable garden next to a village workshop, plastic pipes and green "
    "lettuce, old laptop on a wooden table",
    "bai_dat_quy_hoach_bo_de": "empty plot of land with concrete boundary stakes for subdivision, river dike path, "
    "rice fields and sunset on the horizon",
}
DEFAULT_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
]


class ImageGenError(Exception):
    pass


class ImageRequest(BaseModel):
    id: str
    kind: Literal["character", "scene"]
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


class GeneratedAsset(BaseModel):
    request: ImageRequest
    path: Path
    generated: bool


class ImageBackend(Protocol):
    name: str

    def generate(self, request: ImageRequest) -> Path: ...


class HttpClient(Protocol):
    def post_json(self, url: str, payload: dict[str, Any]) -> dict[str, Any]: ...
    def get_json(self, url: str) -> dict[str, Any]: ...
    def get_bytes(self, url: str, params: dict[str, str]) -> bytes: ...


# ----------------------------------------------------------------- prompt pack
def _seed(asset_id: str, shot: str) -> int:
    return zlib.crc32(f"{asset_id}:{shot}".encode()) % 2**31


def build_requests(bible: WorldBible, only: str | None = None, ids: list[str] | None = None) -> list[ImageRequest]:
    if only not in (None, "chars", "scenes"):
        raise ImageGenError("--only must be 'chars' or 'scenes'")
    known = {c.id for c in bible.characters} | {loc.id for loc in bible.locations}
    for asset_id in ids or []:
        if asset_id not in known:
            raise ImageGenError(f"unknown id: {asset_id}")
    reqs: list[ImageRequest] = []
    if only != "scenes":
        for c in bible.characters:
            shots = {
                "hero": (f"{STYLE_PREFIX}, {c.seed_prompt}", f"assets/characters/{c.id}.png"),
                "sheet": (
                    f"{STYLE_PREFIX}, character turnaround reference sheet with front, side and back views, "
                    f"plain grey studio background, same outfit, of: {c.seed_prompt}",
                    f"assets/characters/{c.id}_sheet.png",
                ),
                "expressions": (
                    f"{STYLE_PREFIX}, expression sheet, 3x3 grid of facial expressions (happy, angry, shocked, "
                    f"smug, sad, embarrassed, scared, laughing, thinking) of: {c.seed_prompt}",
                    f"assets/characters/{c.id}_expressions.png",
                ),
            }
            for shot, (prompt, out) in shots.items():
                reqs.append(
                    ImageRequest(
                        id=c.id,
                        kind="character",
                        shot=shot,
                        title=c.name,
                        prompt=prompt,
                        negative=NEGATIVE,
                        seed=_seed(c.id, shot),
                        out_path=out,
                    )
                )
    if only != "chars":
        for loc in bible.locations:
            desc = SCENE_PROMPTS.get(loc.id, f"{loc.name}. {loc.description}")
            reqs.append(
                ImageRequest(
                    id=loc.id,
                    kind="scene",
                    shot="master",
                    title=loc.name,
                    prompt=f"{STYLE_PREFIX}, empty establishing scene with no characters, wide shot with open space "
                    f"in the lower half for characters, {desc}",
                    negative=NEGATIVE,
                    seed=_seed(loc.id, "master"),
                    out_path=loc.scene_image,
                )
            )
    if ids:
        reqs = [r for r in reqs if r.id in ids]
    return reqs


def write_prompt_pack(bible: WorldBible, path: Path) -> None:
    pack = {
        "channel": bible.channel_name,
        "village": bible.village_name,
        "style_prefix": STYLE_PREFIX,
        "negative": NEGATIVE,
        "requests": [r.model_dump() for r in build_requests(bible)],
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


def build_workflow(request: ImageRequest, checkpoint: str) -> dict[str, Any]:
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


class ComfyUIBackend:
    """Zero-cost local backend: a ComfyUI server running in `devapp` on the RTX 3060."""

    name = "comfyui"

    def __init__(
        self,
        root: Path,
        url: str,
        http: HttpClient,
        checkpoint: str = "sd_xl_base_1.0.safetensors",
        sleep: Callable[[float], None] = time.sleep,
        max_polls: int = 180,
        poll_interval: float = 1.0,
    ) -> None:
        self.root, self.url, self.http, self.checkpoint = root, url.rstrip("/"), http, checkpoint
        self.sleep, self.max_polls, self.poll_interval = sleep, max_polls, poll_interval

    def generate(self, request: ImageRequest) -> Path:
        resp = self.http.post_json(f"{self.url}/prompt", {"prompt": build_workflow(request, self.checkpoint)})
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
    if name == "comfyui":
        return ComfyUIBackend(root, cfg.comfyui_url, HttpxClient(), checkpoint=cfg.comfyui_checkpoint)
    raise ImageGenError(f"unknown backend '{name}' (use placeholder|comfyui)")


def generate_assets(
    requests: list[ImageRequest], backend: ImageBackend, root: Path, overwrite: bool = False
) -> list[GeneratedAsset]:
    results: list[GeneratedAsset] = []
    for req in requests:
        target = root / req.out_path
        if target.exists() and not overwrite:
            results.append(GeneratedAsset(request=req, path=target, generated=False))
            continue
        results.append(GeneratedAsset(request=req, path=backend.generate(req), generated=True))
    return results
