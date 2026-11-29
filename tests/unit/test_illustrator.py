from pathlib import Path

import pytest
from PIL import Image, ImageChops

from vcu_studio.config import StudioConfig
from vcu_studio.core.html_parser import parse_proposal
from vcu_studio.engines import illustrator
from vcu_studio.engines.image_gen import ImageRequest, build_requests, make_backend


@pytest.fixture
def bible(proposal_html: str):  # type: ignore[no-untyped-def]
    return parse_proposal(proposal_html, universe_name="U", village_name="Vườn Cừa", channel_name="C")[0]


def test_every_asset_is_drawn_and_distinct(bible, root: Path) -> None:  # type: ignore[no-untyped-def]
    backend = illustrator.IllustratedBackend(root)
    reqs = [r for r in build_requests(bible) if r.shot in ("master", "hero", "angle_back", "expr_shocked")]
    assert len(reqs) == 10 * 4 + 14
    images = []
    for r in reqs:
        out = backend.generate(r)
        img = Image.open(out)
        assert img.size == (1080, 1920) and img.mode == "RGB"
        images.append(img)
    heroes = [Image.open(root / c.image) for c in bible.characters]
    for a, b in zip(heroes, heroes[1:], strict=False):
        assert ImageChops.difference(a, b).getbbox() is not None
    scenes = [Image.open(root / loc.scene_image) for loc in bible.locations]
    assert len({s.tobytes() for s in scenes}) == len(scenes)


def test_unknown_ids_and_shots_fall_back(root: Path) -> None:
    b = illustrator.IllustratedBackend(root)
    char = ImageRequest(
        id="stranger",
        kind="character",
        shot="weird",
        title="Lạ",
        prompt="p",
        negative="n",
        seed=1,
        out_path="assets/c.png",
    )
    scene = ImageRequest(
        id="nowhere",
        kind="scene",
        shot="master",
        title="Đâu đó",
        prompt="p",
        negative="n",
        seed=1,
        out_path="assets/s.png",
    )
    assert Image.open(b.generate(char)).size == (1080, 1920)
    expr = char.model_copy(update={"kind": "model", "shot": "expr_laughing"})
    assert Image.open(b.generate(expr)).size == (1080, 1920)
    assert Image.open(b.generate(scene)).size == (1080, 1920)
    angle = scene.model_copy(update={"kind": "angle", "shot": "angle_aerial", "out_path": "assets/s/aerial.png"})
    assert Image.open(b.generate(angle)).size == (1080, 1920)  # a camera angle is drawn as its scene


def test_font_fallback(root: Path) -> None:
    b = illustrator.IllustratedBackend(root, font_candidates=["/missing.ttf"])
    char = ImageRequest(
        id="cau_vang",
        kind="character",
        shot="hero",
        title="Cậu Vàng",
        prompt="p",
        negative="n",
        seed=1,
        out_path="assets/c.png",
    )
    assert b.generate(char).exists()


def test_make_backend_knows_illustrated(root: Path) -> None:
    assert isinstance(make_backend("illustrated", root, StudioConfig()), illustrator.IllustratedBackend)
    assert StudioConfig().image_backend == "illustrated"


def test_specs_cover_the_cast(bible) -> None:  # type: ignore[no-untyped-def]
    assert {c.id for c in bible.characters} == set(illustrator.SPECS)
    assert {loc.id for loc in bible.locations} == set(illustrator.SCENES)


def test_unloadable_font_is_skipped(root: Path) -> None:
    b = illustrator.IllustratedBackend(root, font_candidates=[__file__])
    char = ImageRequest(
        id="cau_vang",
        kind="character",
        shot="hero",
        title="Cậu Vàng",
        prompt="p",
        negative="n",
        seed=1,
        out_path="assets/c.png",
    )
    assert b.generate(char).exists()
