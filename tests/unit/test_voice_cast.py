"""Every character of the universe has one locked voice that fits who they are."""

import json
from itertools import combinations
from pathlib import Path

from vcu_studio.core.voice_profiles import DEFAULT_PROFILES, HOAI, NAM

BIBLE = json.loads((Path(__file__).parents[2] / "data" / "world_bible.json").read_text("utf-8"))
WOMEN = {
    "ba_tam", "be_na", "chi_dau", "bay_lanh", "ba_cong_do", "sao_may_40", "thu_ky_meo_xiem",
    "ba_thanh_tra_cho_san", "meo_munchkin", "ba_lan",
}  # fmt: skip


def _number(value: str) -> int:
    return int(value.rstrip("%").removesuffix("Hz"))


def test_the_whole_universe_has_a_voice_of_the_right_gender() -> None:
    assert set(DEFAULT_PROFILES) == {c["id"] for c in BIBLE["characters"]}
    for cid, p in DEFAULT_PROFILES.items():
        assert p.edge_voice == (HOAI if cid in WOMEN else NAM), cid
        assert p.region and p.vocal_tics and p.emotions[0] == "normal", cid


def test_settings_stay_in_a_natural_range() -> None:
    for cid, p in DEFAULT_PROFILES.items():
        assert 0.84 <= p.timbre <= 1.16, cid
        assert -18 <= _number(p.edge_pitch) <= 18, cid
        assert -22 <= _number(p.edge_rate) <= 22, cid


def test_no_two_characters_share_a_voice() -> None:
    """Same base voice: timbre, pitch or pace must differ enough to hear."""
    clashes = [
        (a.character_id, b.character_id)
        for a, b in combinations(DEFAULT_PROFILES.values(), 2)
        if a.edge_voice == b.edge_voice
        and abs(a.timbre - b.timbre) < 0.035 - 1e-9  # float noise
        and abs(_number(a.edge_pitch) - _number(b.edge_pitch)) < 6
        and abs(_number(a.edge_rate) - _number(b.edge_rate)) < 12
    ]
    assert clashes == []


def test_characters_who_share_scenes_differ_in_timbre_or_clearly_in_pitch() -> None:
    circles = [
        ["tam_coi", "bay_lanh", "be_bi", "meo_munchkin"],
        ["cau_vu", "thu_ky_meo_xiem", "mr_meo_anh", "lao_hac_den", "ong_bec_gie_nghiem"],
        ["ong_cao_quy_hoach", "ong_trau_mong", "ong_tac_ke", "ong_cu_meo", "chuyen_vien_lua", "cau_am_poodle"],
        ["ong_quan", "cau_hai", "lao_luong", "bao_ngao", "tuan_seo", "ba_lan"],
        ["cau_vang", "meo_muop", "ba_tam", "den_dat_dai"],
    ]
    for circle in circles:
        for a, b in combinations([DEFAULT_PROFILES[c] for c in circle], 2):
            if a.edge_voice == b.edge_voice:
                assert abs(a.timbre - b.timbre) >= 0.03 or abs(_number(a.edge_pitch) - _number(b.edge_pitch)) >= 10, (
                    a.character_id,
                    b.character_id,
                )


def test_voice_follows_personality() -> None:
    p = DEFAULT_PROFILES
    assert _number(p["ong_trau_mong"].edge_rate) <= -15 and p["ong_trau_mong"].timbre <= 0.88  # slow and heavy
    assert p["be_bi"].timbre == max(v.timbre for v in p.values())  # the little child
    assert _number(p["cau_vu"].edge_rate) < 0  # never raises his voice, never hurries
    assert _number(p["cau_hai"].edge_rate) > _number(p["ong_quan"].edge_rate)  # hot-headed son, measured father
