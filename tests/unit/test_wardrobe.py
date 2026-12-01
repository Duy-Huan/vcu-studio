"""Unit tests for the zero-token Wardrobe Library & Event Overlays engine (active from Episode 3+)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image
from typer.testing import CliRunner

from vcu_studio.cli import app
from vcu_studio.core.models import Character, Location, Voice, WorldBible
from vcu_studio.core.script_models import DialogueLine, EpisodeScript
from vcu_studio.engines import talk_video
from vcu_studio.engines.wardrobe import (
    CHARACTER_STYLES,
    DEFAULT_OVERLAYS,
    MIN_EPISODE,
    WardrobeError,
    character_overlay_path,
    compose_character_overlay,
    import_overlay,
    init_character_wardrobes,
    init_wardrobe_library,
    load_manifest,
    overlay_path,
    resolve_wardrobe_plan,
)


def _line(cid: str, text: str = "Nói chuyện vui vẻ nghen bà con!") -> DialogueLine:
    return DialogueLine(character_id=cid, text=text)


def _script(
    *,
    title: str = "Chuyện quán trà đá",
    topic: str = "Tám chuyện xóm làng",
    location_id: str = "quan_tra_da_dau_ngo",
    characters: list[str] | None = None,
    overrides: dict[str, str] | None = None,
) -> EpisodeScript:
    cast = characters or ["cau_vang", "ba_tam"]
    return EpisodeScript(
        title=title,
        topic=topic,
        summary=topic,
        location_id=location_id,
        characters=cast,
        hook=[_line(cast[0])],
        banter=[_line(cast[-1])],
        twist=[_line(cast[0], "Câu chốt hài hước của xóm làng Vườn Cừa!")],
        post_credit=[_line(cast[-1])],
        new_setup="Setup tập sau",
        new_setup_characters=cast,
        wardrobe_overrides=overrides or {},
    )


def _bible(location_id: str = "quan_tra_da_dau_ngo", cast: list[str] | None = None) -> WorldBible:
    ids = cast or ["cau_vang", "ba_tam"]
    chars = [
        Character(
            id=cid,
            name=cid,
            species="dog",
            role="villager",
            faction="tra_da",
            faction_label="Tra Da",
            look="tank top",
            personality="funny",
            running_gag="gag",
            seed_prompt="dog",
            voice=Voice(edge_voice="vi-VN-NamMinhNeural", ref_wav=f"assets/voices/{cid}.wav"),
            image=f"assets/characters/{cid}.png",
        )
        for cid in ids
    ]
    loc = Location(
        id=location_id,
        name=location_id,
        frequency=0.2,
        description="desc",
        scene_image=f"assets/scenes/{location_id}.png",
        character_crops={"left": [0, 0, 100, 100]},
    )
    return WorldBible(
        universe_name="VCU",
        village_name="Vuon Cua",
        channel_name="Anh em Vuon Cua",
        characters=chars,
        conflicts=[],
        locations=[loc],
        phases=[],
    )


def test_wardrobe_inactive_before_episode_3() -> None:
    assert MIN_EPISODE == 3
    script = _script(title="Mưa lũ ngập ngõ", location_id="phong_vip_huong_bien", overrides={"cau_vang": "formal_vest"})
    for ep in (1, 2):
        plan = resolve_wardrobe_plan(script, ep)
        assert plan.active is False
        assert plan.event_id is None
        assert plan.assignments == {}


def test_wardrobe_detects_context_events_from_episode_3() -> None:
    vip = resolve_wardrobe_plan(_script(location_id="phong_vip_huong_bien"), episode=3)
    assert vip.active is True
    assert vip.event_id == "vip_formal"
    assert vip.assignments == {"cau_vang": "formal_vest", "ba_tam": "formal_vest"}

    rain = resolve_wardrobe_plan(_script(title="Mùa mưa lũ Tam Kỳ", topic="Nước ngập đầu ngõ"), episode=16)
    assert rain.event_id == "rain_flood"
    assert rain.assignments["cau_vang"] == "rain_poncho"

    neutral = resolve_wardrobe_plan(_script(), episode=4)
    assert neutral.active is True
    assert neutral.event_id is None
    assert neutral.assignments == {}


def test_wardrobe_overrides_take_precedence_and_support_none() -> None:
    script = _script(
        location_id="phong_vip_huong_bien",
        overrides={"cau_vang": "tour_badge", "ba_tam": "none", "ghost": "formal_vest"},
    )
    plan = resolve_wardrobe_plan(script, episode=5)
    assert plan.assignments == {"cau_vang": "tour_badge"}


def test_wardrobe_ignores_unknown_override_id() -> None:
    script = _script(overrides={"cau_vang": "not_a_real_outfit"})
    plan = resolve_wardrobe_plan(script, episode=5)
    assert plan.assignments == {}


def test_init_wardrobe_library_and_skip_existing(tmp_path: Path) -> None:
    created = init_wardrobe_library(tmp_path)
    assert len(created) == len(DEFAULT_OVERLAYS)
    manifest = load_manifest(tmp_path)
    assert set(manifest.overlays) == set(DEFAULT_OVERLAYS)
    for oid in DEFAULT_OVERLAYS:
        img = Image.open(tmp_path / overlay_path(oid))
        assert img.mode == "RGBA"

    # Second run without overwrite skips all existing overlays
    assert init_wardrobe_library(tmp_path, overwrite=False) == []
    # With overwrite=True regenerates all
    assert len(init_wardrobe_library(tmp_path, overwrite=True)) == len(DEFAULT_OVERLAYS)


def test_import_overlay_from_open_source_png(tmp_path: Path) -> None:
    src = tmp_path / "cc0_hat.png"
    Image.new("RGB", (128, 128), (220, 40, 40)).save(src)

    entry = import_overlay(
        tmp_path,
        "custom_hat",
        src,
        anchor="head",
        source="https://opengameart.org/content/cc0-hats",
        license_name="CC0-1.0",
    )
    assert entry.id == "custom_hat"
    assert entry.anchor == "head"
    assert entry.license == "CC0-1.0"
    saved = Image.open(tmp_path / entry.path)
    assert saved.mode == "RGBA"
    assert "custom_hat" in load_manifest(tmp_path).overlays


def test_import_overlay_validation_errors(tmp_path: Path) -> None:
    with pytest.raises(WardrobeError, match="missing"):
        import_overlay(tmp_path, "x", tmp_path / "nope.png", anchor="head")

    src = tmp_path / "ok.png"
    Image.new("RGBA", (32, 32), (0, 0, 0, 0)).save(src)
    with pytest.raises(WardrobeError, match="anchor"):
        import_overlay(tmp_path, "x", src, anchor="invalid_anchor")  # type: ignore[arg-type]


def test_compose_character_overlay_and_caching(tmp_path: Path) -> None:
    init_wardrobe_library(tmp_path)
    master = tmp_path / "assets/characters/cau_vang/model/master.png"
    master.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (512, 768), (200, 180, 150)).save(master)

    out1 = compose_character_overlay(tmp_path, "cau_vang", "formal_vest")
    assert out1.exists()
    assert Image.open(out1).size == (512, 768)
    mtime = out1.stat().st_mtime_ns

    # Second call reuses cache without rewriting
    out2 = compose_character_overlay(tmp_path, "cau_vang", "formal_vest")
    assert out2 == out1
    assert out2.stat().st_mtime_ns == mtime


def test_compose_character_overlay_errors(tmp_path: Path) -> None:
    with pytest.raises(WardrobeError, match="master"):
        compose_character_overlay(tmp_path, "cau_vang", "formal_vest")

    master = tmp_path / "assets/characters/cau_vang/model/master.png"
    master.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (100, 100), (100, 100, 100)).save(master)
    with pytest.raises(WardrobeError, match="overlay"):
        compose_character_overlay(tmp_path, "cau_vang", "formal_vest")


def test_talk_video_cast_references_uses_wardrobe_from_ep3(tmp_path: Path) -> None:
    init_wardrobe_library(tmp_path)
    for cid in ("cau_vang", "ba_tam"):
        p = tmp_path / f"assets/characters/{cid}/model/master.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (256, 384), (180, 160, 140)).save(p)

    script = _script(location_id="phong_vip_huong_bien")
    bible = _bible(location_id="phong_vip_huong_bien")

    # Episode 2 -> raw masters (no overlay)
    refs_ep2 = talk_video.cast_references(script, bible, root=tmp_path, episode=2)
    assert refs_ep2[0] == "assets/characters/cau_vang/model/master.png"

    # Episode 3 -> zero-token composited overlay cache!
    refs_ep3 = talk_video.cast_references(script, bible, root=tmp_path, episode=3)
    assert refs_ep3[0] == "assets/wardrobe/cache/cau_vang__formal_vest.png"
    assert (tmp_path / refs_ep3[0]).exists()

    # If overlay PNG missing on disk -> safe fallback to master.png
    (tmp_path / overlay_path("formal_vest")).unlink()
    refs_fallback = talk_video.cast_references(script, bible, root=tmp_path, episode=3)
    assert refs_fallback[0] == "assets/characters/cau_vang/model/master.png"


def test_cli_wardrobe_commands(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VCU_HOME", str(tmp_path))
    runner = CliRunner()

    res_init = runner.invoke(app, ["wardrobe", "init"])
    assert res_init.exit_code == 0, res_init.output
    assert "wardrobe" in res_init.output.lower()

    # Also cover init when data/world_bible.json exists
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    (tmp_path / "data" / "world_bible.json").write_text(_bible().model_dump_json(), encoding="utf-8")
    res_init2 = runner.invoke(app, ["wardrobe", "init"])
    assert res_init2.exit_code == 0, res_init2.output
    assert "8 character outfits" in res_init2.output

    src_png = tmp_path / "os_scarf.png"
    Image.new("RGBA", (64, 64), (200, 30, 30, 255)).save(src_png)
    res_imp = runner.invoke(
        app,
        [
            "wardrobe",
            "import",
            "red_scarf",
            str(src_png),
            "--anchor",
            "neck",
            "--source",
            "CC0-pack",
            "--license",
            "CC0",
        ],
    )
    assert res_imp.exit_code == 0, res_imp.output

    script_file = tmp_path / "ep_003.json"
    script_file.write_text(_script(location_id="phong_vip_huong_bien").model_dump_json(), encoding="utf-8")
    res_plan = runner.invoke(app, ["wardrobe", "plan", "--script", str(script_file), "--episode", "3"])
    assert res_plan.exit_code == 0, res_plan.output
    payload = json.loads(res_plan.output)
    assert payload["active"] is True
    assert payload["event_id"] == "vip_formal"

    # Error path on import missing file
    res_err = runner.invoke(app, ["wardrobe", "import", "bad", str(tmp_path / "missing.png")])
    assert res_err.exit_code != 0


def test_init_character_wardrobes_creates_4_outfits_per_character(tmp_path: Path) -> None:
    bible = _bible(cast=["cau_vang", "ba_tam"])
    created = init_character_wardrobes(tmp_path, bible)
    assert len(created) == len(bible.characters) * len(CHARACTER_STYLES)
    for cid in ("cau_vang", "ba_tam"):
        for style in CHARACTER_STYLES:
            rel = character_overlay_path(cid, style)
            img = Image.open(tmp_path / rel)
            assert img.mode == "RGBA"
    # Second run without overwrite skips all
    assert init_character_wardrobes(tmp_path, bible, overwrite=False) == []
    # Overwrite regenerates all
    assert len(init_character_wardrobes(tmp_path, bible, overwrite=True)) == len(created)


def test_talk_video_prefers_character_specific_outfit_over_shared(tmp_path: Path) -> None:
    bible = _bible(location_id="phong_vip_huong_bien")
    init_wardrobe_library(tmp_path)
    init_character_wardrobes(tmp_path, bible)
    for cid in ("cau_vang", "ba_tam"):
        p = tmp_path / f"assets/characters/{cid}/model/master.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (256, 384), (180, 160, 140)).save(p)

    script = _script(location_id="phong_vip_huong_bien")
    refs = talk_video.cast_references(script, bible, root=tmp_path, episode=4)
    assert refs[0] == "assets/wardrobe/cache/cau_vang__char_cau_vang_formal.png"
    assert (tmp_path / refs[0]).exists()


def test_rendered_outfits_beat_the_flat_overlays_and_add_new_occasions(tmp_path: Path) -> None:
    for cid in ("cau_vang", "ba_tam"):
        master = tmp_path / f"assets/characters/{cid}/model/master.png"
        master.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (256, 384), (180, 160, 140)).save(master)
    for rel in ("cau_vang/formal.png", "ba_tam/casual.png"):
        path = tmp_path / "assets/wardrobe/outfits" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (256, 384), (10, 20, 30)).save(path)
    bible = _bible(location_id="phong_vip_huong_bien")
    script = _script(location_id="phong_vip_huong_bien")  # a formal event: picked automatically
    refs = talk_video.cast_references(script, bible, root=tmp_path, episode=3)
    assert refs[0] == "assets/wardrobe/outfits/cau_vang/formal.png"  # no overlay library needed at all
    assert refs[1] == "assets/characters/ba_tam/model/master.png"  # that outfit is not rendered: keep the master
    chosen = script.model_copy(update={"wardrobe_overrides": {"ba_tam": "char_ba_tam_casual", "cau_vang": "none"}})
    refs = talk_video.cast_references(chosen, bible, root=tmp_path, episode=3)
    assert refs[:2] == ["assets/characters/cau_vang/model/master.png", "assets/wardrobe/outfits/ba_tam/casual.png"]
    before = talk_video.cast_references(chosen, bible, root=tmp_path, episode=2)
    assert before[1] == "assets/characters/ba_tam/model/master.png"
