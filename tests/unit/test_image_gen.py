import json
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image

from vcu_studio.config import StudioConfig
from vcu_studio.core.html_parser import parse_proposal
from vcu_studio.engines import character_model as cm
from vcu_studio.engines import image_gen
from vcu_studio.engines import scene_angles as sa
from vcu_studio.engines.image_gen import (
    ComfyUIBackend,
    HttpxClient,
    ImageGenError,
    ImageRequest,
    PlaceholderBackend,
    build_requests,
    build_workflow,
    character_subject,
    generate_assets,
    make_backend,
    midjourney_prompt,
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


MODEL_PER_CHAR = len(cm.all_parts("x")) + 1  # angles + expressions + face angles + mouth shapes + hero


def test_build_requests_counts(bible) -> None:  # type: ignore[no-untyped-def]
    reqs = build_requests(bible)
    assert len(reqs) == 10 + 10 * MODEL_PER_CHAR + 14 + 14 * len(sa.ANGLES)
    master = next(r for r in reqs if r.id == "cau_vang" and r.shot == "master")
    assert master.kind == "character" and master.reference is None
    assert master.out_path == cm.master_path("cau_vang") and "Chihuahua" in master.prompt
    hero = next(r for r in reqs if r.id == "cau_vang" and r.shot == "hero")
    assert "Chihuahua" in hero.prompt and "Vuon Cua" in hero.prompt
    assert hero.out_path == "assets/characters/cau_vang.png" and hero.kind == "model"
    assert hero.reference == cm.master_path("cau_vang")
    assert hero.seed == next(r for r in build_requests(bible) if r.id == "cau_vang" and r.shot == "hero").seed
    back = next(r for r in reqs if r.id == "cau_vang" and r.shot == "angle_back")
    assert back.out_path == cm.part_path("cau_vang", "angle", "back") and back.reference == master.out_path
    expr = next(r for r in reqs if r.id == "cau_vang" and r.shot == "expr_smug")
    assert expr.out_path == cm.part_path("cau_vang", "expr", "smug")
    assert (expr.width, expr.height, expr.gen_width, expr.gen_height) == (1080, 1080, 1024, 1024)
    scene = next(r for r in reqs if r.kind == "scene" and r.id == "tap_hoa_ba_tam")
    assert scene.out_path == "assets/scenes/tap_hoa_ba_tam.png" and "grocery" in scene.prompt
    assert (hero.width, hero.height) == (1080, 1920)


def test_build_requests_filters(bible) -> None:  # type: ignore[no-untyped-def]
    assert len(build_requests(bible, only="masters")) == 10
    assert len(build_requests(bible, only="model")) == 10 * MODEL_PER_CHAR
    assert len(build_requests(bible, only="scenes")) == 14
    assert len(build_requests(bible, only="angles")) == 14 * len(sa.ANGLES)
    assert len(build_requests(bible, only="angles", ids=["ben_song_tam_ky"])) == len(sa.ANGLES)
    assert [r.id for r in build_requests(bible, ids=["be_na"], only="model")] == ["be_na"] * MODEL_PER_CHAR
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
    assert (
        len(data["requests"]) == 10 + 10 * MODEL_PER_CHAR + 14 + 14 * len(sa.ANGLES)
        and "negative" in data
        and data["channel"] == "Anh em Vườn Cừa"
    )
    assert data["scene_negative"] == image_gen.SCENE_NEGATIVE
    assert all(r["midjourney"].endswith(f"--seed {r['seed']}") for r in data["requests"])


# ------------------------------------------------------------ 3D hybrid look
def test_character_subject_strips_photoreal_tags() -> None:
    assert character_subject("Pug dog with glasses, natural sunlight, photorealistic 9:16") == (
        "Pug dog with glasses, natural sunlight"
    )
    assert character_subject("Chihuahua at tea stall, photorealistic cinematic 9:16") == "Chihuahua at tea stall"
    assert character_subject("cat in alley, 9:16") == "cat in alley"
    assert character_subject("plain dog") == "plain dog"


def test_character_prompts_are_3d_characters_in_real_world(bible) -> None:  # type: ignore[no-untyped-def]
    chars = build_requests(bible, only="masters") + build_requests(bible, only="model")
    for r in chars:
        assert image_gen.CHARACTER_STYLE in r.prompt
        assert "photorealistic 9:16" not in r.prompt and "photorealistic cinematic 9:16" not in r.prompt
        assert r.negative == image_gen.NEGATIVE
    style = image_gen.CHARACTER_STYLE
    assert "3D animated" in style and "real fur" in style and "adult" in style
    # FLUX ignores negatives (cfg 1): the realism has to be stated positively, and no baby/chibi wording
    for childish in ("chubby", "big glossy eyes", "cartoon face"):
        assert childish not in style
    hero = next(r for r in chars if r.id == "bac_truong_thon" and r.shot == "hero")
    assert "Pug" in hero.prompt and image_gen.HERO_BACKDROP in hero.prompt
    assert "photorealistic real-world" in image_gen.HERO_BACKDROP and "Huong Tra" in image_gen.HERO_BACKDROP
    master = next(r for r in chars if r.id == "bac_truong_thon" and r.shot == "master")
    assert master.prompt.startswith("Official character model sheet master") and "grey" in master.prompt
    assert image_gen.HERO_BACKDROP not in master.prompt
    assert image_gen.CHARACTER_APPEARANCE["bac_truong_thon"] in master.prompt
    for r in chars:
        if r.kind == "model":  # everything derived from the locked master keeps its identity
            assert r.prompt.startswith(image_gen.KEEP_IDENTITY), r.shot
            assert r.reference == cm.master_path(r.id)
    side = next(r for r in chars if r.id == "bac_truong_thon" and r.shot == "angle_profile_left")
    assert cm.ANGLES["profile_left"] in side.prompt and image_gen.HERO_BACKDROP not in side.prompt
    assert "same relaxed neutral pose" in side.prompt
    walk = next(r for r in chars if r.id == "bac_truong_thon" and r.shot == "angle_walk_cycle_side")
    assert cm.ANGLE_POSES["walk_cycle_side"] in walk.prompt and "neutral pose" not in walk.prompt
    face = next(r for r in chars if r.id == "bac_truong_thon" and r.shot == "face_profile_right")
    assert cm.FACE_ANGLES["profile_right"] in face.prompt and "close-up" in face.prompt.lower()
    assert (face.width, face.height) == (1080, 1080)
    mouth = next(r for r in chars if r.id == "bac_truong_thon" and r.shot == "mouth_o")
    assert cm.VISEMES["o"] in mouth.prompt and mouth.out_path == cm.part_path("bac_truong_thon", "mouth", "o")
    shock = next(r for r in chars if r.id == "bac_truong_thon" and r.shot == "expr_shocked")
    assert cm.EXPRESSIONS["shocked"] in shock.prompt and "head-and-shoulders" in shock.prompt
    for banned in ("3d render", "cartoon", "CGI"):
        assert banned not in image_gen.NEGATIVE
    assert "flat 2d" in image_gen.NEGATIVE


def test_scene_prompts_stay_photoreal(bible) -> None:  # type: ignore[no-untyped-def]
    for r in build_requests(bible, only="scenes"):
        assert r.prompt.startswith(image_gen.SCENE_STYLE) and "3D animated" not in r.prompt
        assert r.negative == image_gen.SCENE_NEGATIVE


def test_midjourney_prompt() -> None:
    r = req(Path("."), prompt="a dog, warm light", negative="text, blurry", seed=3_000_000_000)
    assert midjourney_prompt(r) == "a dog, warm light --ar 9:16 --style raw --v 7 --no text, blurry --seed 3000000000"


def test_flux_workflow() -> None:
    wf = build_workflow(req(Path("."), seed=9), "flux1-dev-fp8.safetensors", model="flux")
    assert wf["4"]["inputs"]["ckpt_name"] == "flux1-dev-fp8.safetensors"
    assert wf["5"]["class_type"] == "EmptySD3LatentImage"
    assert wf["5"]["inputs"]["width"] == 832 and wf["5"]["inputs"]["height"] == 1472
    assert wf["35"]["class_type"] == "FluxGuidance" and wf["35"]["inputs"]["guidance"] == 3.5
    assert wf["35"]["inputs"]["conditioning"] == ["6", 0]
    k = wf["3"]["inputs"]
    assert k["seed"] == 9 and k["cfg"] == 1.0 and k["steps"] == 20 and k["sampler_name"] == "euler"
    assert k["scheduler"] == "simple" and k["positive"] == ["35", 0] and k["negative"] == ["7", 0]
    assert wf["6"]["inputs"]["text"] == "a dog" and wf["7"]["inputs"]["text"] == ""


def test_flux_schnell_uses_four_steps() -> None:
    wf = build_workflow(req(Path(".")), "flux1-schnell-fp8.safetensors", model="flux")
    assert wf["3"]["inputs"]["steps"] == 4


def test_sdxl_workflow_unchanged() -> None:
    wf = build_workflow(req(Path(".")), "sd_xl_base_1.0.safetensors", model="sdxl")
    assert wf["5"]["class_type"] == "EmptyLatentImage" and "35" not in wf
    assert wf["7"]["inputs"]["text"] == "bad" and wf["3"]["inputs"]["cfg"] == 6.5


def test_unknown_workflow_model() -> None:
    with pytest.raises(ImageGenError, match="model"):
        build_workflow(req(Path(".")), "x", model="dalle")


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
        self.uploads: list[tuple[str, str, bytes]] = []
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

    def post_file(self, url: str, filename: str, data: bytes) -> dict[str, Any]:
        self.uploads.append((url, filename, data))
        return {"name": filename, "subfolder": "vcu", "type": "input"}


def test_comfy_generates_and_resizes(root: Path) -> None:
    http = FakeHttp(ready_after=3)
    sleeps: list[float] = []
    b = ComfyUIBackend(root, "http://c:8188", http, model="sdxl", sleep=sleeps.append)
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


def test_comfy_flux_payload(root: Path) -> None:
    http = FakeHttp()
    ComfyUIBackend(root, "http://c", http, sleep=lambda s: None).generate(req(root))
    assert http.posts[0][1]["prompt"]["35"]["class_type"] == "FluxGuidance"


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
    assert c.post_file("http://x/upload/image", "m.png", b"png") == {"prompt_id": "p"}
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
    comfy = make_backend("comfyui", root, StudioConfig())
    assert isinstance(comfy, ComfyUIBackend)
    assert comfy.model == "flux" and comfy.checkpoint == "flux1-dev-fp8.safetensors"
    sdxl = make_backend("comfyui", root, StudioConfig(comfyui_model="sdxl", comfyui_checkpoint="s.safetensors"))
    assert isinstance(sdxl, ComfyUIBackend) and sdxl.model == "sdxl" and sdxl.checkpoint == "s.safetensors"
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
        img = Image.new("RGB", (64, 64), "green")  # two tones: a real picture passes the blank/palette QC
        for x in range(32, 64):
            for y in range(64):
                img.putpixel((x, y), (200, 40, 40))
        img.save(p, format="PNG")
        return p


def test_generate_assets_skips_existing(bible, root: Path) -> None:  # type: ignore[no-untyped-def]
    be = FakeBackend(root)
    reqs = build_requests(bible, only="scenes")
    first = generate_assets(reqs, be, root)
    assert len(first) == 14 and all(a.generated for a in first)
    again = generate_assets(reqs, be, root)
    assert not any(a.generated for a in again) and len(be.calls) == 14
    forced = generate_assets(reqs, be, root, overwrite=True)
    assert all(a.generated for a in forced) and len(be.calls) == 28


def test_scene_prompts_are_anchored_in_huong_tra(bible) -> None:  # type: ignore[no-untyped-def]
    """Locations must look like the real Hương Trà village (Vườn Cừa), not a generic Vietnamese village."""
    assert set(image_gen.SCENE_PROMPTS) == {loc.id for loc in bible.locations}
    for loc_id, desc in image_gen.SCENE_PROMPTS.items():
        assert "Huong Tra" in desc and "Tam Ky" in desc, loc_id
        assert "cua hedge" not in desc and "che tau" not in desc, loc_id  # 'cừa' is not a hedge
    assert image_gen.SCENE_PROMPTS["xuong_han_cu_ti"] != image_gen.SCENE_PROMPTS["vuon_rau_thay_hung"]
    assert "sua" in image_gen.SCENE_PROMPTS["quan_tra_da_dau_ngo"] and "banyan" in image_gen.HUONG_TRA_LOOK
    assert "Tam Ky river" in image_gen.SCENE_PROMPTS["bai_dat_quy_hoach_bo_de"]
    assert "Tam Ky river" in image_gen.SCENE_PROMPTS["ben_song_tam_ky"]
    assert "karaoke" in image_gen.SCENE_PROMPTS["quan_karaoke_xom"]
    assert "mi Quang" in image_gen.SCENE_PROMPTS["quan_mi_quang_com_ga"]
    for r in build_requests(bible, only="scenes"):
        assert image_gen.HUONG_TRA_LOOK in r.prompt


# ------------------------------------------------- keyframes & seasons (Hương Trà)
def test_character_appearance_has_no_setting(bible) -> None:  # type: ignore[no-untyped-def]
    assert {c.id for c in bible.characters} <= set(image_gen.CHARACTER_APPEARANCE)
    for cid, look in image_gen.CHARACTER_APPEARANCE.items():
        for setting in ("tea stall", "grocery store", "workshop", "garden", "alley", "gate", "road", "9:16"):
            assert setting not in look, (cid, setting)
    assert image_gen.appearance_of(bible.characters[0]) == image_gen.CHARACTER_APPEARANCE[bible.characters[0].id]
    stranger = bible.characters[0].model_copy(update={"id": "new_guy", "seed_prompt": "A goat, photorealistic 9:16"})
    assert image_gen.appearance_of(stranger) == "A goat"


def test_season_for_month() -> None:
    assert [image_gen.season_for_month(m) for m in (3, 4)] == ["spring_bloom"] * 2
    assert {image_gen.season_for_month(m) for m in range(5, 11)} == {"summer"}
    assert {image_gen.season_for_month(m) for m in (11, 12, 1, 2)} == {"winter"}
    assert image_gen.resolve_season("winter", 4) == "winter"
    assert image_gen.resolve_season("auto", 4) == "spring_bloom"
    with pytest.raises(ImageGenError, match="season"):
        image_gen.resolve_season("monsoon", 1)


def test_season_changes_scene_prompts(bible) -> None:  # type: ignore[no-untyped-def]
    bloom = build_requests(bible, only="scenes", season="spring_bloom")
    winter = build_requests(bible, only="scenes", season="winter")
    assert all(image_gen.SEASON_LOOK["spring_bloom"] in r.prompt for r in bloom)
    assert all(image_gen.SEASON_LOOK["winter"] in r.prompt for r in winter)
    assert "golden-yellow" in image_gen.SEASON_LOOK["spring_bloom"] and "leafless" in image_gen.SEASON_LOOK["winter"]
    assert (
        build_requests(bible, only="scenes")[0].prompt
        == build_requests(bible, only="scenes", season="summer")[0].prompt
    )
    with pytest.raises(ImageGenError, match="season"):
        build_requests(bible, season="monsoon")


def test_keyframe_requests(bible) -> None:  # type: ignore[no-untyped-def]
    assert not any(r.kind == "keyframe" for r in build_requests(bible))  # keyframes are opt-in
    kfs = build_requests(bible, only="keyframes")
    assert len(kfs) == 10 * 14 and all(r.kind == "keyframe" for r in kfs)
    one = build_requests(bible, only="keyframes", ids=["cau_vang"], locations=["tap_hoa_ba_tam"], season="winter")
    assert len(one) == 1
    kf = one[0]
    assert kf.id == "cau_vang" and kf.shot == "tap_hoa_ba_tam"
    assert (
        kf.out_path
        == "assets/keyframes/tap_hoa_ba_tam/cau_vang.png"
        == image_gen.keyframe_path("tap_hoa_ba_tam", "cau_vang")
    )
    assert kf.prompt.startswith(image_gen.KEEP_IDENTITY) and image_gen.CHARACTER_STYLE in kf.prompt
    assert kf.reference == cm.master_path("cau_vang")
    assert image_gen.HERO_BACKDROP not in kf.prompt
    assert image_gen.CHARACTER_APPEARANCE["cau_vang"] in kf.prompt
    assert image_gen.SCENE_PROMPTS["tap_hoa_ba_tam"] in kf.prompt and image_gen.SEASON_LOOK["winter"] in kf.prompt
    assert kf.prompt.index(image_gen.SCENE_PROMPTS["tap_hoa_ba_tam"]) < kf.prompt.index("Chihuahua")
    assert kf.negative == image_gen.NEGATIVE and kf.title.startswith("Cậu Vàng @ ")
    assert kf.seed == next(r for r in build_requests(bible, only="model") if r.shot == "hero").seed
    with pytest.raises(ImageGenError, match="unknown location"):
        build_requests(bible, only="keyframes", locations=["moon"])
    with pytest.raises(ImageGenError, match="only"):
        build_requests(bible, only="frames")


def test_rustic_comedy_style_and_hero_actions(bible) -> None:  # type: ignore[no-untyped-def]
    style = image_gen.CHARACTER_STYLE
    assert "Vietnamese countryside comedy" in style and "middle-aged adult Vietnamese villager" in style
    assert set(image_gen.HERO_ACTION) == {c.id for c in bible.characters}
    for r in build_requests(bible, only="model"):
        if r.shot == "hero":
            assert image_gen.HERO_ACTION[r.id] in r.prompt, r.id
    # product placement / look-alikes: no real brands, no famous cartoon cats
    joined = " ".join([style, *image_gen.HERO_ACTION.values(), *image_gen.CHARACTER_APPEARANCE.values()])
    assert "iPhone" not in joined and "Apple" not in joined
    assert "cheap old Android phone" in image_gen.HERO_ACTION["meo_muop"]
    assert "striped" in image_gen.CHARACTER_APPEARANCE["meo_muop"]
    assert "cracking" in image_gen.HERO_ACTION["cau_vang"]  # running gag: the red stool cracks


# ------------------------------------------- locked character model sheets (Kontext)
def test_kontext_workflow() -> None:
    r = req(Path("."), reference="assets/characters/cau_vang/model/master.png", kind="model", seed=9)
    wf = image_gen.kontext_workflow(r, "vcu/master.png", image_gen.KontextModels())
    assert wf["10"]["class_type"] == "UNETLoader"
    assert wf["10"]["inputs"]["unet_name"] == "flux1-dev-kontext_fp8_scaled.safetensors"
    assert wf["11"]["inputs"] == {
        "clip_name1": "clip_l.safetensors",
        "clip_name2": "t5xxl_fp8_e4m3fn.safetensors",
        "type": "flux",
    }
    assert wf["12"]["inputs"]["vae_name"] == "ae.safetensors"
    assert wf["20"] == {"class_type": "LoadImage", "inputs": {"image": "vcu/master.png"}}
    assert wf["23"]["class_type"] == "ReferenceLatent" and wf["23"]["inputs"]["latent"] == ["22", 0]
    assert wf["35"]["inputs"]["conditioning"] == ["23", 0]
    ks = wf["3"]["inputs"]
    assert ks["model"] == ["10", 0] and ks["positive"] == ["35", 0] and ks["negative"] == ["7", 0]
    assert ks["seed"] == 9 and ks["cfg"] == 1.0 and ks["latent_image"] == ["5", 0]
    assert wf["7"]["class_type"] == "ConditioningZeroOut"
    assert wf["6"]["inputs"] == {"text": "a dog", "clip": ["11", 0]}
    assert wf["8"]["inputs"]["vae"] == ["12", 0]
    assert wf["5"]["inputs"]["width"] == 832


def test_comfy_uploads_reference_and_uses_kontext(root: Path) -> None:
    master = root / "assets/characters/cau_vang/model/master.png"
    master.parent.mkdir(parents=True)
    Image.new("RGB", (90, 160), "red").save(master)
    http = FakeHttp()
    kontext = image_gen.KontextModels(unet="k.safetensors")
    b = ComfyUIBackend(root, "http://c", http, kontext=kontext, sleep=lambda s: None)
    out = b.generate(req(root, kind="model", shot="angle_back", reference=str(master.relative_to(root))))
    assert out.exists()
    url, name, data = http.uploads[0]
    assert url == "http://c/upload/image" and name == "cau_vang__master.png" and data == master.read_bytes()
    wf = http.posts[0][1]["prompt"]
    assert (
        wf["20"]["inputs"]["image"] == "vcu/cau_vang__master.png" and wf["10"]["inputs"]["unet_name"] == "k.safetensors"
    )
    with pytest.raises(ImageGenError, match="reference image missing"):
        b.generate(req(root, kind="model", reference="assets/nope.png"))


def test_make_backend_kontext_models(root: Path) -> None:
    cfg = StudioConfig(comfyui_kontext_unet="u.safetensors", comfyui_vae="v.safetensors")
    comfy = make_backend("comfyui", root, cfg)
    assert isinstance(comfy, ComfyUIBackend)
    assert comfy.kontext.unet == "u.safetensors" and comfy.kontext.vae == "v.safetensors"
    assert comfy.kontext.clip_l == "clip_l.safetensors" and comfy.kontext.t5 == "t5xxl_fp8_e4m3fn.safetensors"


def test_generate_assets_enforces_locked_masters(bible, root: Path) -> None:  # type: ignore[no-untyped-def]
    be = FakeBackend(root)
    masters = build_requests(bible, only="masters", ids=["cau_vang"])
    model = build_requests(bible, only="model", ids=["cau_vang"])
    # unlocked: derived images are blocked, never drawn from an unapproved master
    res = generate_assets(masters + model, be, root)
    assert [a.request.shot for a in res if a.generated] == ["master"]
    assert all(a.blocked for a in res if a.request.kind == "model") and len(be.calls) == 1
    assert not (root / cm.sheet_path("cau_vang")).exists()
    # the director approves the master and locks it
    cm.lock_character(root, "cau_vang", datetime(2026, 11, 28))
    res = generate_assets(masters + model, be, root, overwrite=True)
    locked_master = next(a for a in res if a.request.shot == "master")
    assert not locked_master.generated and not locked_master.blocked  # a locked master is never regenerated
    assert all(a.generated for a in res if a.request.kind == "model")
    assert cm.master_path("cau_vang") not in be.calls[1:]
    assert (root / cm.sheet_path("cau_vang")).exists() and (root / cm.expressions_path("cau_vang")).exists()
    assert (root / cm.faces_path("cau_vang")).exists()
    assert json.loads((root / cm.manifest_path("cau_vang")).read_text())["missing"] == 0
    # tampering with a locked master stops the whole batch
    Image.new("RGB", (90, 160), "blue").save(root / cm.master_path("cau_vang"))
    with pytest.raises(ImageGenError, match="changed since it was locked"):
        generate_assets(model, be, root, overwrite=True)


def test_signs_are_vietnamese_and_the_gate_reads_huong_tra(bible) -> None:  # type: ignore[no-untyped-def]
    """FLUX invented Chinese characters on the village gate: every scene/keyframe asks for Vietnamese signs."""
    assert 'reads "HƯƠNG TRÀ"' in image_gen.SCENE_PROMPTS["cong_lang_bang_tin"]
    assert "Chinese" in image_gen.VIETNAMESE_SIGNS and "Vietnamese" in image_gen.VIETNAMESE_SIGNS
    assert "chinese characters" in image_gen.SCENE_NEGATIVE
    for r in build_requests(bible, only="scenes") + build_requests(bible, only="keyframes"):
        assert image_gen.VIETNAMESE_SIGNS in r.prompt, r.out_path


def test_gate_scene_gets_its_name_painted(bible, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    reqs = build_requests(bible, only="scenes")
    gate = next(r for r in reqs if r.id == "cong_lang_bang_tin")
    assert gate.sign_text == "HƯƠNG TRÀ" and all(r.sign_text is None for r in reqs if r is not gate)
    painted: list[tuple[str, str]] = []
    monkeypatch.setattr(image_gen, "paint_sign", lambda p, t, f: painted.append((Path(p).name, t)))
    generate_assets(reqs, FakeBackend(root), root)
    assert painted == [("cong_lang_bang_tin.png", "HƯƠNG TRÀ")]
    generate_assets(reqs, FakeBackend(root), root)  # existing images are skipped and not repainted
    assert len(painted) == 1


def test_comfyui_waits_long_enough_for_a_busy_queue(root: Path) -> None:
    """A Kontext image takes ~3 min; a couple of prompts queued ahead must not abort a whole batch."""
    backend = ComfyUIBackend(root, "http://c:8188", http=object())  # type: ignore[arg-type]
    assert backend.max_polls * backend.poll_interval >= 30 * 60


def test_scene_angle_requests(bible) -> None:  # type: ignore[no-untyped-def]
    """Each location gets a set of camera angles edited from its scene master, like an actor's turnaround."""
    reqs = build_requests(bible, only="angles", season="winter")
    river = [r for r in reqs if r.id == "ben_song_tam_ky"]
    assert [r.shot for r in river] == [f"angle_{a}" for a in sa.ANGLES]
    master = next(loc for loc in bible.locations if loc.id == "ben_song_tam_ky").scene_image
    for r in river:
        assert r.kind == "angle" and r.reference == master
        assert r.out_path == sa.angle_path("ben_song_tam_ky", r.shot.removeprefix("angle_"))
        # a real camera pose for the multiple-angles LoRA: its exact trigger format, nothing else
        assert r.prompt == sa.POSES[r.shot.removeprefix("angle_")] and r.prompt.startswith("<sks> ")
        assert r.negative == image_gen.SCENE_NEGATIVE and (r.width, r.height) == (1080, 1920)
    assert len({r.seed for r in river}) == len(sa.ANGLES)
    assert all(r.sign_text is None for r in reqs)  # an edited view keeps the board of the repaired master


def test_generate_scene_angles_needs_the_master(bible, root: Path) -> None:  # type: ignore[no-untyped-def]
    be = FakeBackend(root)
    angles = build_requests(bible, only="angles", ids=["ben_song_tam_ky"])
    # no scene master yet: angles wait for it (scenes are not character-locked)
    res = generate_assets(angles, be, root)
    assert all(a.blocked and not a.generated for a in res) and be.calls == []
    scenes = build_requests(bible, only="scenes", ids=["ben_song_tam_ky"])
    res = generate_assets(scenes + angles, be, root)
    assert all(a.generated and not a.blocked for a in res) and len(be.calls) == 1 + len(sa.ANGLES)
    assert (root / sa.sheet_path("ben_song_tam_ky")).exists()
    manifest = json.loads((root / sa.manifest_path("ben_song_tam_ky")).read_text())
    assert manifest["missing"] == 0 and manifest["master"] == scenes[0].out_path


def test_httpx_client_post_empty_accepts_an_empty_reply() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200)

    HttpxClient(httpx.MockTransport(handler)).post_empty("http://x/free", {"unload_models": True})
    assert seen == ["http://x/free"]


def test_angle_requests_use_the_qwen_camera_workflow(bible, root: Path) -> None:  # type: ignore[no-untyped-def]
    r = build_requests(bible, only="angles", ids=["ben_song_tam_ky"])[1]
    fast = image_gen.camera_workflow(r, "vcu/master.png", image_gen.CameraModels())  # the default
    fast_nodes = list(fast.values())
    fast_loras = [n["inputs"]["lora_name"] for n in fast_nodes if n["class_type"] == "LoraLoaderModelOnly"]
    assert any("multiple-angles" in x for x in fast_loras) and any("Lightning" in x for x in fast_loras)
    fast_sampler = next(n for n in fast_nodes if n["class_type"] == "KSampler")["inputs"]
    assert (fast_sampler["steps"], fast_sampler["cfg"]) == (4, 1.0)
    # full sampling stays available, but it measured slower and further from the master than the 4-step setting
    wf = image_gen.camera_workflow(r, "vcu/master.png", image_gen.CameraModels(accurate=True))
    nodes = list(wf.values())
    kinds = [n["class_type"] for n in nodes]
    loras = [n["inputs"]["lora_name"] for n in nodes if n["class_type"] == "LoraLoaderModelOnly"]
    assert any("multiple-angles" in x for x in loras) and not any("Lightning" in x for x in loras)
    assert next(n for n in nodes if n["class_type"] == "LoraLoaderModelOnly")["inputs"]["strength_model"] == 1.0
    texts = [n["inputs"]["prompt"] for n in nodes if n["class_type"] == "TextEncodeQwenImageEditPlus"]
    assert texts[0] == r.prompt and "changed layout" in texts[1] and r.negative in texts[1]
    assert kinds.count("TextEncodeQwenImageEditPlus") == 2 and kinds.count("FluxKontextMultiReferenceLatentMethod") == 2
    assert next(n for n in nodes if n["class_type"] == "CLIPLoader")["inputs"]["type"] == "qwen_image"
    sampler = next(n for n in nodes if n["class_type"] == "KSampler")["inputs"]
    assert (sampler["steps"], sampler["cfg"], sampler["seed"]) == (32, 4.0, r.seed)
    assert next(n for n in nodes if n["class_type"] == "LoadImage")["inputs"]["image"] == "vcu/master.png"
    assert "SaveImage" in kinds
    ref = root / str(r.reference)
    ref.parent.mkdir(parents=True, exist_ok=True)
    ref.write_bytes(b"png")
    backend = image_gen.ComfyUIBackend(root, "http://x", _UploadOnly())  # type: ignore[arg-type]
    assert any(n["class_type"] == "TextEncodeQwenImageEditPlus" for n in backend._workflow(r).values())


class _UploadOnly:
    def post_file(self, url: str, filename: str, data: bytes) -> dict[str, str]:
        return {"name": filename}
