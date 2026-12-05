import json
from pathlib import Path
from typing import Any

import pytest

from vcu_studio.core.duration_policy import DurationPolicy
from vcu_studio.core.lore_manager import LoreManager
from vcu_studio.core.models import EpisodeCommit
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines.news_scraper import NewsItem
from vcu_studio.engines.script_builder import (
    BriefError,
    build_director_brief,
    render_brief_prompt,
    script_to_commit,
    validate_and_save_script,
    validate_script,
)

P = DurationPolicy()


def brief(lore: LoreManager, **kw: Any):  # type: ignore[no-untyped-def]
    return build_director_brief(lore.load_bible(), lore.load_state(), P, **kw)


def commit(lm: LoreManager, chars: list[str], **kw: Any) -> None:
    base: dict[str, Any] = dict(
        title="t", summary="s", characters=chars, location_id="quan_tra_da_dau_ngo", duration_sec=70
    )
    base.update(kw)
    lm.commit_episode(EpisodeCommit(**base))


# ------------------------------------------------------------------- briefs
def test_brief_basics(lore: LoreManager) -> None:
    b = brief(lore, topic="giá vàng")
    assert (b.episode, b.phase, b.is_finale) == (1, 1, False)
    assert b.headline == "giá vàng" and b.news == []
    assert len(b.characters) >= 2 and b.conflict is not None and b.conflict.id == "conflict_1"
    assert b.location.id in {loc.id for loc in lore.load_bible().locations}
    assert b.easter_eggs and b.pay_off_setup is None
    assert b.word_range == (186, 252) and (b.min_sec, b.max_sec) == (61.0, 90.0)
    assert any("61" in r and "1 phút" in r for r in b.rules)
    assert any(
        "hài hước" in r and "ẩn dụ" in r and "dễ hiểu" in r and "trend thời sự" in r and "trong làng" in r
        for r in b.rules
    )
    assert any("`shot`" in r and "không ép số lần" in r and "không xếp hàng ngang" in r for r in b.rules)


def test_brief_structure_is_contiguous_and_fills_target(lore: LoreManager) -> None:
    layers = brief(lore).structure
    assert [x.name for x in layers] == ["hook", "banter", "twist", "post_credit"]
    assert layers[0].start_sec == 0.0
    for a, b in zip(layers, layers[1:], strict=False):
        assert a.end_sec == b.start_sec
    assert layers[-1].end_sec == pytest.approx(73.0, abs=0.2)
    assert sum(x.word_budget for x in layers) > 150


def test_brief_headline_sources(lore: LoreManager) -> None:
    news = [NewsItem(title="Xăng tăng giá", summary="", source="s", url="u")]
    assert brief(lore, news=news).headline == "Xăng tăng giá"
    assert brief(lore, news=news, topic="khác").headline == "khác"
    assert brief(lore).headline == "Chuyện thường ngày ở Vườn Cừa"
    assert brief(lore, news=news).news == news


def test_brief_avoids_repeating_last_conflict(lore: LoreManager) -> None:
    first = brief(lore)
    assert first.conflict is not None
    commit(lore, first.conflict.characters)
    second = brief(lore)
    assert second.conflict is not None and second.conflict.id != first.conflict.id
    assert [e.episode for e in second.recent_episodes] == [1]


def test_brief_character_override(lore: LoreManager) -> None:
    b = brief(lore, characters=["cau_vang", "meo_muop"])
    assert [c.id for c in b.characters] == ["cau_vang", "meo_muop"] and b.conflict is None
    b2 = brief(lore, characters=["cu_ti", "be_na"])
    assert b2.conflict is not None and b2.conflict.id == "conflict_1"
    with pytest.raises(BriefError, match="ghost"):
        brief(lore, characters=["ghost"])


def test_brief_scene_override(lore: LoreManager) -> None:
    assert brief(lore, scene_id="tap_hoa_ba_tam").location.id == "tap_hoa_ba_tam"
    with pytest.raises(BriefError, match="mars"):
        brief(lore, scene_id="mars")


def test_brief_without_conflicts(lore: LoreManager) -> None:
    bible = lore.load_bible()
    bible.conflicts = []
    b = build_director_brief(bible, lore.load_state(), P)
    assert b.conflict is None and [c.id for c in b.characters] == ["cau_vang", "meo_muop"]


def test_brief_location_is_deterministic_per_episode(lore: LoreManager) -> None:
    assert brief(lore).location.id == brief(lore).location.id


def test_brief_finale(lore: LoreManager) -> None:
    s = lore.load_state()
    s.episode_count = 11
    lore.save_state(s)
    b = brief(lore)
    assert b.is_finale and len(b.characters) == 10 and "Đại hội Họp Xóm" in b.finale_note
    assert b.location.id == "quan_tra_da_dau_ngo"
    s.episode_count = 47
    lore.save_state(s)
    b = brief(lore)
    assert b.phase == 4 and b.finale_note == ""


def test_brief_easter_eggs_use_debts_and_history(lore: LoreManager) -> None:
    b = brief(lore, characters=["cau_vang", "meo_muop"])
    assert any("15.000" in e for e in b.easter_eggs) and any("5.000" in e for e in b.easter_eggs)
    commit(lore, ["cau_vang"], new_setup="Có khách lạ", canon_events=["Ghế gãy"])
    b = brief(lore, characters=["cau_vang"])
    assert any("Ghế gãy" in e for e in b.easter_eggs)
    assert b.pay_off_setup is not None and b.pay_off_setup.id == "setup-001"
    assert any("setup-001" in r for r in b.rules)


def test_brief_easter_egg_fallback_to_running_gag(lore: LoreManager) -> None:
    b = brief(lore, characters=["anh_ba_shiper", "be_na"])
    assert b.easter_eggs[0].startswith("Running gag của Anh Ba Shiper")


def test_brief_missing_assets(lore: LoreManager, root: Path) -> None:
    b = brief(lore, characters=["cau_vang"], root=root)
    assert any("cau_vang" in m for m in b.missing_assets) and any(".png" in m for m in b.missing_assets)
    (root / "assets/characters").mkdir(parents=True)
    (root / "assets/characters/cau_vang.png").write_bytes(b"x")
    b = brief(lore, characters=["cau_vang"], root=root, scene_id="tap_hoa_ba_tam")
    assert not any("cau_vang" in m for m in b.missing_assets)
    assert brief(lore).missing_assets == []


def test_render_prompt(lore: LoreManager) -> None:
    text = render_brief_prompt(brief(lore, topic="giá vàng"))
    assert "giá vàng" in text and "186" in text and "252" in text and "61" in text and "Anh em Vườn Cừa" in text


# --------------------------------------------------------------- validation
def codes(report: Any) -> set[str]:
    return {i.code for i in report.errors}


def val(lore: LoreManager, script: dict[str, Any]):  # type: ignore[no-untyped-def]
    return validate_script(EpisodeScript.model_validate(script), lore.load_bible(), lore.load_state(), P)


def test_valid_sample(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    r = val(lore, sample_script)
    assert r.ok and r.errors == [] and 61 <= r.estimated_seconds <= 90 and r.word_count > 186


def test_too_short_is_rejected(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    sample_script["banter"] = sample_script["banter"][:1]
    r = val(lore, sample_script)
    assert "DURATION_TOO_SHORT" in codes(r) and not r.ok
    assert r.errors[0].words_delta and r.errors[0].words_delta > 0


def test_55_seconds_script_is_rejected(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    """Regression guard for the 45-60s spec: a script around 55s must NOT pass."""
    for _ in range(3):
        words = sum(
            len(x["text"].split()) for k in ("hook", "banter", "twist", "post_credit") for x in sample_script[k]
        )
        pauses = sum(x["pause_after_sec"] for k in ("hook", "banter", "twist", "post_credit") for x in sample_script[k])
        if words / 2.9 + pauses <= 56:
            break
        sample_script["banter"].pop()
    assert "DURATION_TOO_SHORT" in codes(val(lore, sample_script))


def test_too_long(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    sample_script["banter"] = sample_script["banter"] * 3
    assert "DURATION_TOO_LONG" in codes(val(lore, sample_script))


def test_hook_too_long(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    sample_script["hook"][0]["text"] = "từ " * 40
    assert "HOOK_TOO_LONG" in codes(val(lore, sample_script))


def test_empty_layer(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    sample_script["twist"] = []
    assert "EMPTY_LAYER" in codes(val(lore, sample_script))


def test_unknown_refs(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    sample_script["characters"].append("ghost")
    sample_script["location_id"] = "mars"
    sample_script["banter"][0]["character_id"] = "ghost2"
    c = codes(val(lore, sample_script))
    assert {"UNKNOWN_CHARACTER", "UNKNOWN_LOCATION", "SPEAKER_NOT_IN_CAST"} <= c


def test_no_easter_egg(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    sample_script["easter_eggs"] = []
    assert "NO_EASTER_EGG" in codes(val(lore, sample_script))


def test_must_pay_off_open_setup(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    commit(lore, ["cau_vang"], new_setup="Có khách lạ")
    assert "MUST_PAY_OFF_SETUP" in codes(val(lore, sample_script))
    sample_script["pays_off_setup_id"] = "setup-999"
    assert "BAD_SETUP" in codes(val(lore, sample_script))
    sample_script["pays_off_setup_id"] = "setup-001"
    assert val(lore, sample_script).ok


def test_pay_off_without_open_setup_is_bad(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    sample_script["pays_off_setup_id"] = "setup-001"
    assert "BAD_SETUP" in codes(val(lore, sample_script))


def test_finale_requires_full_cast(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    s = lore.load_state()
    s.episode_count = 11
    lore.save_state(s)
    assert "FINALE_CAST_INCOMPLETE" in codes(val(lore, sample_script))
    relaxed = validate_script(
        EpisodeScript.model_validate(sample_script), lore.load_bible(), lore.load_state(), P, finale_full_cast=False
    )
    assert "FINALE_CAST_INCOMPLETE" not in codes(
        relaxed
    )  # the production line turns the rule off (config finale_full_cast)


def test_sensitive_content(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    sample_script["banter"][0]["text"] += " chuyện tôn giáo"
    assert "SENSITIVE_CONTENT" in codes(val(lore, sample_script))


# ------------------------------------------------------------------- saving
def test_validate_and_save(lore: LoreManager, root: Path, sample_script: dict[str, Any]) -> None:
    res = validate_and_save_script(json.dumps(sample_script), lore.load_bible(), lore.load_state(), P, root)
    assert res.ok and res.path == root / "output/ep_001/script.json"
    assert json.loads(res.path.read_text(encoding="utf-8"))["title"] == sample_script["title"]  # type: ignore[union-attr]
    res2 = validate_and_save_script(sample_script, lore.load_bible(), lore.load_state(), P, root)
    assert res2.ok


def test_validate_and_save_rejects_without_writing(
    lore: LoreManager, root: Path, sample_script: dict[str, Any]
) -> None:
    sample_script["banter"] = sample_script["banter"][:1]
    res = validate_and_save_script(sample_script, lore.load_bible(), lore.load_state(), P, root)
    assert not res.ok and res.path is None and not (root / "output").exists()


def test_validate_and_save_schema_errors(lore: LoreManager, root: Path) -> None:
    for bad in ("not json", "[1]", {"title": "x"}):
        res = validate_and_save_script(bad, lore.load_bible(), lore.load_state(), P, root)  # type: ignore[arg-type]
        assert not res.ok and res.errors[0].code == "SCHEMA"


def test_script_to_commit(sample_script: dict[str, Any]) -> None:
    c = script_to_commit(EpisodeScript.model_validate(sample_script), 71.5)
    assert c.duration_sec == 71.5 and c.new_setup and c.characters == ["cau_vang", "meo_muop", "ba_tam"]
    assert c.debt_changes[0].delta == -5000 and c.canon_events == ["Chân ghế nhựa đỏ của Cậu Vàng bị gãy"]


def test_script_model_helpers(sample_script: dict[str, Any]) -> None:
    s = EpisodeScript.model_validate(sample_script)
    assert [layer for layer, _ in s.ordered_lines()][0] == "hook" and s.word_count() > 150 and s.pause_total() > 0
    assert s.layer_seconds("hook", 2.9) > 0


def test_render_prompt_includes_conflict_and_finale(lore: LoreManager) -> None:
    s = lore.load_state()
    s.episode_count = 11
    lore.save_state(s)
    text = render_brief_prompt(brief(lore))
    assert "Tuyến xung đột" in text and "Tập chốt Phase" in text


def test_brief_scene_present_but_character_image_missing(lore: LoreManager, root: Path) -> None:
    (root / "assets/scenes").mkdir(parents=True)
    (root / "assets/scenes/tap_hoa_ba_tam.png").write_bytes(b"x")
    b = brief(lore, characters=["cau_vang"], root=root, scene_id="tap_hoa_ba_tam")
    assert b.missing_assets == ["character image: cau_vang (assets/characters/cau_vang.png)"]


def test_brief_carries_dialect_and_vocal_tics(lore: LoreManager) -> None:
    b = brief(lore, characters=["ba_tam", "cau_vang"])
    assert any("răng" in n and "rứa" in n for n in b.dialect_notes)
    ba_tam = next(c for c in b.characters if c.id == "ba_tam")
    assert "Mi liệu hồn" in ba_tam.vocal_tics and "Quảng Nam" in ba_tam.region
    assert any("vocal tics" in r.lower() or "phương ngữ" in r.lower() for r in b.rules)
    assert "Mi liệu hồn" in render_brief_prompt(b)


def test_validation_counts_spoken_words(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    base = val(lore, sample_script).word_count
    sample_script["hook"][0]["text"] += " Nợ 15k nha"  # 3 written tokens, 5 spoken words
    assert val(lore, sample_script).word_count == base + 5
