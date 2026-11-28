import pytest

from vcu_studio.core.html_parser import ParseError, parse_proposal

NAMES = dict(universe_name="Vũ Trụ Điện Ảnh Vườn Cừa (VCU)", village_name="Vườn Cừa", channel_name="Anh em Vườn Cừa")


def parse(html: str):  # type: ignore[no-untyped-def]
    return parse_proposal(html, **NAMES)


def test_characters(proposal_html: str) -> None:
    bible, _ = parse(proposal_html)
    assert [c.id for c in bible.characters] == [
        "cau_vang",
        "meo_muop",
        "ba_tam",
        "bac_truong_thon",
        "anh_ba_shiper",
        "den_dat_dai",
        "cu_ti",
        "thay_giao_hung",
        "be_na",
        "chi_dau",
    ]
    c = bible.characters[0]
    assert c.name == "Cậu Vàng" and c.species == "Chó Chihuahua" and c.role == "Bình luận viên vỉa hè"
    assert c.faction == "tra_da" and c.faction_label == "Phe Trà Đá"
    assert c.seed_prompt.startswith("Anthropomorphic Chihuahua")
    assert c.look and c.personality and c.running_gag
    assert c.voice.edge_voice.startswith("vi-VN-") and c.image == "assets/characters/cau_vang.png"
    assert bible.characters[5].name == 'Thằng Đen "Đất Đai"'
    assert all(ch.voice.ref_wav == f"assets/voices/{ch.id}/normal.wav" for ch in bible.characters)


def test_branding(proposal_html: str) -> None:
    bible, state = parse(proposal_html)
    assert bible.village_name == "Vườn Cừa" and bible.channel_name == "Anh em Vườn Cừa"
    assert state.universe_name == NAMES["universe_name"]


def test_conflicts(proposal_html: str) -> None:
    bible, _ = parse(proposal_html)
    assert len(bible.conflicts) == 4
    assert bible.conflicts[0].characters == ["cu_ti", "be_na", "den_dat_dai"]
    assert bible.conflicts[1].characters == ["thay_giao_hung", "den_dat_dai"]
    assert bible.conflicts[3].characters == ["ba_tam", "chi_dau", "bac_truong_thon"]
    assert bible.conflicts[0].title and bible.conflicts[0].description


def test_locations(proposal_html: str) -> None:
    bible, state = parse(proposal_html)
    ids = [loc.id for loc in bible.locations]
    assert ids == state.locations and len(ids) == 14
    # the village hangouts and familiar places added on top of the original 7 master backgrounds
    assert ids[7:] == [
        "quan_nhau_ven_song",
        "quan_karaoke_xom",
        "ben_song_tam_ky",
        "cho_sang_huong_tra",
        "quan_cafe_vong",
        "quan_mi_quang_com_ga",
        "san_dinh_lang",
    ]
    assert bible.locations[7].name == "Quán Nhậu Ven Sông" and bible.locations[8].name == "Quán Karaoke Xóm"
    assert ids[0] == "quan_tra_da_dau_ngo" and ids[4:6] == ["xuong_han_cu_ti", "vuon_rau_thay_hung"]
    assert bible.locations[0].frequency == 0.5
    assert bible.locations[4].frequency == bible.locations[5].frequency == 0.025
    assert bible.locations[4].name == "Xưởng Cơ Khí Cu Tí"
    assert bible.locations[5].name == "Vườn Thầy Hùng"
    loc = bible.locations[0]
    assert loc.scene_image == "assets/scenes/quan_tra_da_dau_ngo.png"
    assert set(loc.character_crops) == {"left", "center", "right"}
    assert all(len(b) == 4 for b in loc.character_crops.values())


def test_phases(proposal_html: str) -> None:
    bible, _ = parse(proposal_html)
    assert [(p.number, p.first_episode, p.last_episode) for p in bible.phases] == [(1, 1, 12), (2, 13, 24), (3, 25, 36)]
    assert bible.phases[0].arc_name == "Khởi Nguyên Vỉa Hè"
    assert bible.phases[2].finale.startswith("Liên Minh Xóm Dưới")


def test_state(proposal_html: str) -> None:
    _, state = parse(proposal_html)
    assert state.episode_count == 0 and state.current_phase == 1
    assert state.characters["cau_vang"].debt_to_ba_tam == 15000
    assert state.characters["ba_tam"].debt_to_ba_tam is None
    assert len(state.active_arcs) == 2 and state.open_setups == []


def test_missing_characters_section(proposal_html: str) -> None:
    with pytest.raises(ParseError, match="characters"):
        parse(proposal_html.replace('id="characters"', 'id="x"'))


def test_missing_relationships_section(proposal_html: str) -> None:
    with pytest.raises(ParseError, match="relationships"):
        parse(proposal_html.replace('id="relationships"', 'id="x"'))


def test_missing_locations_section(proposal_html: str) -> None:
    with pytest.raises(ParseError, match="locations"):
        parse(proposal_html.replace('id="locations"', 'id="x"'))


def test_missing_phases_section(proposal_html: str) -> None:
    with pytest.raises(ParseError, match="phases"):
        parse(proposal_html.replace('id="phases"', 'id="x"'))


def test_missing_json(proposal_html: str) -> None:
    with pytest.raises(ParseError, match="json-block"):
        parse(proposal_html.replace('class="json-block"', 'class="other"'))


def test_bad_json(proposal_html: str) -> None:
    with pytest.raises(ParseError, match="JSON"):
        parse(proposal_html.replace('"current_phase": 1,', '"current_phase": 1,,'))


def test_state_shape_invalid(proposal_html: str) -> None:
    with pytest.raises(ParseError, match="state"):
        parse(proposal_html.replace('"current_phase": 1,', '"current_phase": "abc",'))


def test_character_count_mismatch(proposal_html: str) -> None:
    broken = proposal_html.replace(
        '"be_na": { "faction": "song_ao", "status": "Chuẩn bị mở phiên mega-livestream cuối tuần" },', ""
    )
    with pytest.raises(ParseError, match="characters"):
        parse(broken)


def test_unknown_conflict_character(proposal_html: str) -> None:
    with pytest.raises(ParseError, match="Ai Do"):
        parse(proposal_html.replace('Bé Na "Livestream" + Mèo Mướp + Anh Ba Shiper', "Ai Do + Mèo Mướp"))


def test_missing_field_in_card(proposal_html: str) -> None:
    with pytest.raises(ParseError, match="char-name"):
        parse(proposal_html.replace('<div class="char-name">1. Cậu Vàng</div>', "", 1))


def test_missing_labelled_field(proposal_html: str) -> None:
    with pytest.raises(ParseError, match="Tạo hình"):
        parse(proposal_html.replace("<strong>Tạo hình:</strong>", "<strong>Xxx:</strong>", 1))


def test_location_count_mismatch(proposal_html: str) -> None:
    broken = proposal_html.replace('"vuon_rau_thay_hung",', '"vuon_rau_thay_hung", "extra_loc",')
    with pytest.raises(ParseError, match="locations"):
        parse(broken)


def test_locations_one_to_one(proposal_html: str) -> None:
    bible, _ = parse(proposal_html.replace('"vuon_rau_thay_hung",', ""))
    assert len(bible.locations) == 13 and bible.locations[4].name == "Xưởng Cơ Khí Cu Tí & Vườn Thầy Hùng"


def test_location_bad_badge(proposal_html: str) -> None:
    with pytest.raises(ParseError, match="Tần suất"):
        parse(proposal_html.replace("Bối cảnh #01 • Tần suất 50%", "Bối cảnh #01"))


def test_location_split_needs_ampersand(proposal_html: str) -> None:
    broken = proposal_html.replace("Xưởng Cơ Khí Cu Tí & Vườn Thầy Hùng", "Xưởng Cơ Khí Cu Tí")
    with pytest.raises(ParseError, match="locations"):
        parse(broken)


def test_phase_bad_label(proposal_html: str) -> None:
    with pytest.raises(ParseError, match="phase"):
        parse(proposal_html.replace("(Tập 1 – 12)", "(?)"))


def test_phase_row_too_short(proposal_html: str) -> None:
    with pytest.raises(ParseError, match="phase"):
        parse(proposal_html.replace("<td><strong>Khởi Nguyên Vỉa Hè</strong></td>", ""))
