from itertools import combinations

from vcu_studio.core.voice_profiles import DEFAULT_PROFILES, NAM, timbre_filter

FIRST_CAST = list(DEFAULT_PROFILES.values())[:10]  # their voices were approved in season 1 and must not move
MEN = [p for p in FIRST_CAST if p.edge_voice == NAM]


def test_every_man_has_his_own_fixed_voice() -> None:
    """edge-tts has one Vietnamese male voice: timbre (formants) is what makes seven men sound like seven people."""
    assert len(MEN) == 7
    for a, b in combinations(MEN, 2):
        assert abs(a.timbre - b.timbre) >= 0.025, (a.character_id, b.character_id)
    assert all(0.84 <= p.timbre <= 1.16 for p in MEN)  # beyond this the voice sounds like a cartoon effect


def test_timbre_follows_personality() -> None:
    t = {p.character_id: p.timbre for p in MEN}
    assert t["bac_truong_thon"] == min(t.values())  # the old village head booms
    assert t["meo_muop"] == max(t.values())  # the cheeky cat is thin and bright
    assert t["cu_ti"] < t["thay_giao_hung"] < t["anh_ba_shiper"]


def test_timbre_filter_keeps_the_duration() -> None:
    assert timbre_filter(1.0, 24000) == ""
    assert timbre_filter(0.9, 24000) == "asetrate=21600,aresample=24000,atempo=1.111111"
    assert timbre_filter(1.12, 24000) == "asetrate=26880,aresample=24000,atempo=0.892857"
