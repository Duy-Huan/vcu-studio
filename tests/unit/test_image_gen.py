from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image

from vcu_studio.config import StudioConfig
from vcu_studio.core.html_parser import parse_proposal
from vcu_studio.engines import image_gen
from vcu_studio.engines.image_gen import (
    ComfyUIBackend,
    HttpxClient,
    ImageGenError,
    ImageRequest,
    PlaceholderBackend,
    build_requests,
    generate_assets,
    make_backend,
    write_prompt_pack,
)


@pytest.fixture
def bible(proposal_html: str):  # type: ignore[no-untyped-def]
    return parse_proposal(proposal_html, universe_name="U", village_name="Vườn Cừa", channel_name="Anh em Vườn Cừa")[0]


def req(root: Path, **kw: Any) -> ImageRequest:
    base: dict[str, Any] = dict(
        id="cau_vang",
        kind="character",
        shot="hero",
        title="Cậu Vàng",
        prompt="a dog",
        negative="bad",
        seed=7,
        out_path="assets/characters/cau_vang.png",
    )
    base.update(kw)
    return ImageRequest(**base)


def test_build_requests_counts(bible) -> None:  # type: ignore[no-untyped-def]
    reqs = build_requests(bible)
    assert len(reqs) == 10 * 3 + 7
    hero = next(r for r in reqs if r.id == "cau_vang" and r.shot == "hero")
    assert "Anthropomorphic Chihuahua" in hero.prompt and "Vườn Cừa" in hero.prompt
    assert hero.out_path == "assets/characters/cau_vang.png"
    assert hero.seed == next(r for r in build_requests(bible) if r.id == "cau_vang" and r.shot == "hero").seed
    sheet = next(r for r in reqs if r.id == "cau_vang" and r.shot == "sheet")
    assert sheet.out_path == "assets/characters/cau_vang_sheet.png" and "turnaround" in sheet.prompt
    expr = next(r for r in reqs if r.id == "cau_vang" and r.shot == "expressions")
    assert expr.out_path == "assets/characters/cau_vang_expressions.png"
    scene = next(r for r in reqs if r.kind == "scene" and r.id == "tap_hoa_ba_tam")
    assert scene.out_path == "assets/scenes/tap_hoa_ba_tam.png" and "grocery" in scene.prompt
    assert (hero.width, hero.height) == (1080, 1920)


def test_build_requests_filters(bible) -> None:  # type: ignore[no-untyped-def]
    assert len(build_requests(bible, only="chars")) == 30
    assert len(build_requests(bible, only="scenes")) == 7
    assert [r.id for r in build_requests(bible, ids=["be_na"], only="chars")] == ["be_na"] * 3
    with pytest.raises(ImageGenError, match="only"):
        build_requests(bible, only="zzz")
    with pytest.raises(ImageGenError, match="unknown id"):
        build_requests(bible, ids=["zzz"])


def test_scene_fallback_prompt(bible) -> None:  # type: ignore[no-untyped-def]
    bible.locations[0].id = "custom_place"
    r = next(x for x in build_requests(bible, only="scenes") if x.id == "custom_place")
    assert bible.locations[0].name in r.prompt


def test_write_prompt_pack(bible, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    p = tmp_path / "pack.json"
    write_prompt_pack(bible, p)
    import json

    data = json.loads(p.read_text())
    assert len(data["requests"]) == 37 and "negative" in data and data["channel"] == "Anh em Vườn Cừa"


def test_placeholder_backend(root: Path) -> None:
    out = PlaceholderBackend(root).generate(req(root))
    img = Image.open(out)
    assert img.size == (1080, 1920) and out == root / "assets/characters/cau_vang.png"


def test_placeholder_font_fallback(root: Path) -> None:
    b = PlaceholderBackend(root, font_candidates=["/does/not/exist.ttf"])
    assert Image.open(b.generate(req(root))).size == (1080, 1920)


def test_placeholder_unloadable_font_falls_back(root: Path) -> None:
    b = PlaceholderBackend(root, font_candidates=[__file__])  # exists, but is not a font -> OSError
    assert Image.open(b.generate(req(root, id="x", out_path="assets/x.png"))).size == (1080, 1920)


def test_placeholder_uses_loaded_font(root: Path) -> None:
    from PIL import ImageFont

    loaded: list[int] = []

    def loader(path: str, size: int):  # type: ignore[no-untyped-def]
        loaded.append(size)
        return ImageFont.load_default(size)

    b = PlaceholderBackend(root, font_candidates=[__file__], font_loader=loader)
    assert b.generate(req(root, title="Bà Tám Tạp Hóa", prompt="x " * 200)).exists() and loaded == [84, 34]


def test_default_fonts_constructor(root: Path) -> None:
    assert PlaceholderBackend(root).font_candidates == image_gen.DEFAULT_FONTS


class FakeHttp:
    def __init__(self, ready_after: int = 1, image: bytes | None = None) -> None:
        self.posts: list[tuple[str, dict[str, Any]]] = []
        self.polls = 0
        self.ready_after = ready_after
        buf = Path(__file__).parent / "_tmp.png"
        Image.new("RGB", (832, 1472), "red").save(buf)
        self.image = image if image is not None else buf.read_bytes()
        buf.unlink()

    def post_json(self, url: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.posts.append((url, payload))
        return {"prompt_id": "abc"}

    def get_json(self, url: str) -> dict[str, Any]:
        self.polls += 1
        if self.polls < self.ready_after:
            return {}
        return {"abc": {"outputs": {"9": {"images": [{"filename": "f.png", "subfolder": "", "type": "output"}]}}}}

    def get_bytes(self, url: str, params: dict[str, str]) -> bytes:
        assert params["filename"] == "f.png"
        return self.image


def test_comfy_generates_and_resizes(root: Path) -> None:
    http = FakeHttp(ready_after=3)
    sleeps: list[float] = []
    b = ComfyUIBackend(root, "http://c:8188", http, sleep=sleeps.append)
    out = b.generate(req(root, seed=42))
    assert Image.open(out).size == (1080, 1920)
    url, payload = http.posts[0]
    assert url == "http://c:8188/prompt"
    wf = payload["prompt"]
    assert (
        wf["3"]["inputs"]["seed"] == 42 and wf["6"]["inputs"]["text"] == "a dog" and wf["7"]["inputs"]["text"] == "bad"
    )
    assert wf["5"]["inputs"]["width"] == 832 and wf["5"]["inputs"]["height"] == 1472
    assert len(sleeps) == 2


def test_comfy_timeout(root: Path) -> None:
    b = ComfyUIBackend(root, "http://c", FakeHttp(ready_after=10**6), sleep=lambda s: None, max_polls=3)
    with pytest.raises(ImageGenError, match="timeout"):
        b.generate(req(root))


def test_comfy_no_prompt_id(root: Path) -> None:
    http = FakeHttp()
    http.post_json = lambda url, payload: {}  # type: ignore[method-assign]
    with pytest.raises(ImageGenError, match="prompt_id"):
        ComfyUIBackend(root, "http://c", http, sleep=lambda s: None).generate(req(root))


def test_comfy_empty_outputs(root: Path) -> None:
    http = FakeHttp()
    http.get_json = lambda url: {"abc": {"outputs": {}}}  # type: ignore[method-assign]
    with pytest.raises(ImageGenError, match="no image"):
        ComfyUIBackend(root, "http://c", http, sleep=lambda s: None).generate(req(root))


def test_comfy_bad_image_bytes(root: Path) -> None:
    with pytest.raises(ImageGenError, match="decode"):
        ComfyUIBackend(root, "http://c", FakeHttp(image=b"junk"), sleep=lambda s: None).generate(req(root))


def test_httpx_client() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"prompt_id": "p"})
        if request.url.path == "/view":
            return httpx.Response(200, content=b"bytes")
        return httpx.Response(200, json={"ok": 1})

    c = HttpxClient(transport=httpx.MockTransport(handler))
    assert c.post_json("http://x/prompt", {"a": 1}) == {"prompt_id": "p"}
    assert c.get_json("http://x/history/1") == {"ok": 1}
    assert c.get_bytes("http://x/view", {"filename": "a"}) == b"bytes"


def test_httpx_client_error_status() -> None:
    c = HttpxClient(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    with pytest.raises(ImageGenError, match="500"):
        c.get_json("http://x/h")


def test_httpx_client_connect_error() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    with pytest.raises(ImageGenError, match="down"):
        HttpxClient(transport=httpx.MockTransport(boom)).get_json("http://x")


def test_make_backend(root: Path) -> None:
    assert isinstance(make_backend("placeholder", root, StudioConfig()), PlaceholderBackend)
    assert isinstance(make_backend("comfyui", root, StudioConfig()), ComfyUIBackend)
    with pytest.raises(ImageGenError, match="backend"):
        make_backend("dalle", root, StudioConfig())


class FakeBackend:
    name = "fake"

    def __init__(self, root: Path) -> None:
        self.root = root
        self.calls: list[str] = []

    def generate(self, request: ImageRequest) -> Path:
        self.calls.append(request.out_path)
        p = self.root / request.out_path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
        return p


def test_generate_assets_skips_existing(bible, root: Path) -> None:  # type: ignore[no-untyped-def]
    be = FakeBackend(root)
    reqs = build_requests(bible, only="scenes")
    first = generate_assets(reqs, be, root)
    assert len(first) == 7 and all(a.generated for a in first)
    again = generate_assets(reqs, be, root)
    assert not any(a.generated for a in again) and len(be.calls) == 7
    forced = generate_assets(reqs, be, root, overwrite=True)
    assert all(a.generated for a in forced) and len(be.calls) == 14
