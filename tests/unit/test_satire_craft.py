from typing import Any

import pytest

from vcu_studio.core.html_parser import parse_proposal
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines import satire_craft as sc
from vcu_studio.engines.news_scraper import DEFAULT_FEEDS, NewsItem, is_official


@pytest.fixture
def bible(proposal_html: str):  # type: ignore[no-untyped-def]
    return parse_proposal(proposal_html, universe_name="U", village_name="V", channel_name="C")[0]


def news(title: str, url: str = "https://vnexpress.net/a-1.html", summary: str = "") -> NewsItem:
    return NewsItem(title=title, summary=summary, source="vnexpress", url=url)


def test_official_sources_only() -> None:
    assert set(DEFAULT_FEEDS) == {"vnexpress", "tuoitre", "thanhnien", "vietnamplus", "nhandan", "vtv"}
    assert is_official("https://vnexpress.net/x.html") and is_official("https://www.vietnamplus.vn/a")
    assert is_official("https://baochinhphu.vn/a") and is_official("https://baoquangnam.vn/a")
    assert (
        not is_official("https://ex.vn/vang") and not is_official("") and not is_official("https://fakevnexpress.net/")
    )


def test_knowledge_covers_the_cast_and_the_village(bible) -> None:  # type: ignore[no-untyped-def]
    ids = {c.id for c in bible.characters}
    assert set(sc.VOICES) == ids  # every character has a voice guide
    locs = {loc.id for loc in bible.locations}
    for p in sc.PHENOMENA:
        assert set(p.cast) <= ids and p.location in locs and p.paradox and (p.keywords or p is sc.FALLBACK)
    assert len(sc.DEVICES) >= 6 and len(sc.QUANG_WORDS) >= 10
    assert set(sc.GESTURES) >= {"normal", "angry", "happy", "shocked", "smug", "sad"}


def test_forbidden_topics_by_category() -> None:
    assert sc.forbidden_topics("Giá vàng tăng mạnh") == []
    assert sc.forbidden_topics("Thủ tướng chỉ đạo") == ["chính trị cấp cao"]
    assert sc.forbidden_topics("Lũ cuốn trôi, 3 người thiệt mạng") == ["thảm họa / có người chết"]
    assert sc.forbidden_topics("tranh chấp Biển Đông và chùa") == ["quân sự / chủ quyền", "tôn giáo"]


def test_analyze_official_news_finds_satire_angles() -> None:
    a = sc.analyze_news(news("Sốt đất vùng ven, nhà đầu tư F0 ôm nợ", summary="giá đất ảo"))
    assert a.ok and a.official and a.blocked == []
    first = a.angles[0]
    assert first.phenomenon_id == "sot_dat" and "den_dat_dai" in first.cast and first.paradox
    assert a.devices == sc.DEVICES


def test_analyze_falls_back_to_a_generic_angle() -> None:
    a = sc.analyze_news(news("Thời tiết miền Trung hửng nắng"))
    assert a.ok and [x.phenomenon_id for x in a.angles] == ["si_dien"]


def test_analyze_rejects_unofficial_or_forbidden_news() -> None:
    unofficial = sc.analyze_news(news("Giá vàng tăng", url="https://blog-tin-don.com/x"))
    assert not unofficial.ok and unofficial.issues == ["NO_OFFICIAL_SOURCE"]
    banned = sc.analyze_news(news("Tổng bí thư phát biểu về giá vàng"))
    assert not banned.ok and banned.blocked == ["chính trị cấp cao"] and banned.issues == ["FORBIDDEN_TOPIC"]


def test_story_plan_has_four_acts_with_beats(bible) -> None:  # type: ignore[no-untyped-def]
    analysis = sc.analyze_news(news("Lừa đảo qua app đầu tư, nhiều người mất tiền"))
    angle = analysis.angles[0]
    acts = [
        sc.ActSpec(name=n, start_sec=s, end_sec=e, word_budget=w)
        for n, s, e, w in [
            ("hook", 0, 6, 15),
            ("banter", 6, 52, 130),
            ("twist", 52, 66, 35),
            ("post_credit", 66, 73, 18),
        ]
    ]
    plan = sc.plan_story(analysis, angle, acts, pay_off="Món nợ của Cậu Vàng", easter_eggs=["sổ nợ Bà Tám"])
    assert plan.phenomenon == angle.name and plan.sources == [analysis.news.url]
    assert [a.name for a in plan.acts] == ["hook", "banter", "twist", "post_credit"]
    assert all(a.beats for a in plan.acts) and plan.acts[1].word_budget == 130
    assert "Món nợ của Cậu Vàng" in " ".join(plan.acts[2].beats)
    assert analysis.news.title in plan.logline and angle.paradox in plan.logline
    no_payoff = sc.plan_story(analysis, angle, acts, pay_off=None, easter_eggs=[])
    assert not any("trả" in b for b in no_payoff.acts[2].beats)


def test_dialogue_guide(bible) -> None:  # type: ignore[no-untyped-def]
    cast = [c for c in bible.characters if c.id in ("cau_vang", "ba_tam")]
    g = sc.dialogue_guide(cast)
    assert [v.id for v in g.voices] == ["cau_vang", "ba_tam"]
    assert g.voices[0].catchphrases and g.voices[0].personality == cast[0].personality
    assert g.quang_words == sc.QUANG_WORDS and any("Quảng" in r for r in g.rules)


def _script(sample: dict[str, Any], **kw: Any) -> EpisodeScript:
    return EpisodeScript.model_validate({**sample, **kw})


def test_review_scores_a_strong_script(sample_script: dict[str, Any]) -> None:
    script = _script(
        sample_script,
        sources=["https://vnexpress.net/gia-vang-1.html"],
        fact_basis="Giá vàng miếng vượt 90 triệu/lượng (VnExpress).",
    )
    script.banter[0].text += " Răng rứa, chừ mô có ai tin nghen"
    r = sc.review_script(script)
    codes = {c.code: c.ok for c in r.checks}
    assert codes["SOURCES_OFFICIAL"] and codes["FACT_BASIS"] and codes["QUANG_DIALECT"] and codes["PHENOMENON"]
    assert r.passed and r.score >= sc.PASS_SCORE and r.forbidden == []


def test_review_fails_weak_or_unsafe_scripts(sample_script: dict[str, Any]) -> None:
    weak = sc.review_script(_script(sample_script, sources=["https://ex.vn/x"], easter_eggs=[]))
    failed = {c.code for c in weak.checks if not c.ok}
    assert {"SOURCES_OFFICIAL", "FACT_BASIS", "EASTER_EGG"} <= failed and not weak.passed
    assert all(c.hint for c in weak.checks if not c.ok)
    unsafe = _script(sample_script, sources=["https://vnexpress.net/a"], fact_basis="x")
    unsafe.hook[0].text = "Thủ tướng nói giá vàng"
    r = sc.review_script(unsafe)
    assert r.forbidden == ["chính trị cấp cao"] and not r.passed  # a forbidden topic fails whatever the score
    silent = _script(sample_script, twist=[], new_setup_characters=[])
    silent_codes = {c.code: c.ok for c in sc.review_script(silent).checks}
    assert not silent_codes["TWIST"] and not silent_codes["SETUP"]
    mute = _script(sample_script, characters=[*sample_script["characters"], "chi_dau"])
    assert not {c.code: c.ok for c in sc.review_script(mute).checks}["CAST_SPEAKS"]


def test_plan_actions(sample_script: dict[str, Any]) -> None:
    script = _script(sample_script)
    script.banter[0].action = "đập bàn đứng dậy"
    script.banter[1].emotion = "không_có"
    plan = sc.plan_actions(script)
    assert len(plan) == len(script.ordered_lines())
    assert plan[0].camera == "wide" and plan[1].action == "đập bàn đứng dậy"
    assert plan[2].action == sc.GESTURES["normal"]  # unknown emotion falls back to a talking gesture
    new_acts = [p for p in plan[1:] if p.camera == "cutaway+closeup"]
    assert [p.layer for p in new_acts] == ["twist", "post_credit"]
    assert all(p.camera == "closeup" for p in plan[1:] if p not in new_acts)


def test_dialogue_guide_prioritizes_humor_trend_and_village_context() -> None:
    guide = sc.dialogue_guide([])
    assert any(
        "hài hước" in r and "ẩn dụ" in r and "dễ hiểu" in r and "trend thời sự" in r and "trong làng" in r
        for r in guide.rules
    )
    assert any("`shot`" in r and "không ép số lần" in r and "không xếp hàng ngang" in r for r in guide.rules)
