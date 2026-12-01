import json
from pathlib import Path

import pytest

from vcu_studio.core.html_parser import parse_proposal
from vcu_studio.core.voice_profiles import (
    DEFAULT_PROFILES,
    F5Settings,
    VoiceProfiles,
    apply_profiles_to_bible,
    ensure_voice_data,
    load_profiles,
    save_profiles,
)


def test_first_cast_profiles_match_casting_table() -> None:
    assert len(DEFAULT_PROFILES) == 40  # the whole universe (see test_voice_cast)
    cv = DEFAULT_PROFILES["cau_vang"]
    assert (cv.edge_voice, cv.edge_rate, cv.edge_pitch) == ("vi-VN-NamMinhNeural", "-5%", "-6Hz")
    assert cv.emotions == ["normal", "arrogant", "panicked"] and cv.speed_multiplier == pytest.approx(0.95)
    assert DEFAULT_PROFILES["ba_tam"].emotions == ["normal", "angry", "gossip"]
    assert DEFAULT_PROFILES["ba_tam"].edge_voice == "vi-VN-HoaiMyNeural"
    assert DEFAULT_PROFILES["bac_truong_thon"].emotions == ["normal", "official", "panicked"]
    assert DEFAULT_PROFILES["be_na"].edge_rate == "+20%" and DEFAULT_PROFILES[
        "be_na"
    ].speed_multiplier == pytest.approx(1.2)
    assert (
        DEFAULT_PROFILES["thay_giao_hung"].edge_rate == "+0%"
        and DEFAULT_PROFILES["thay_giao_hung"].speed_multiplier == 1.0
    )
    for p in DEFAULT_PROFILES.values():
        assert p.emotions[0] == "normal" and p.region and p.vocal_tics


def test_f5_defaults() -> None:
    f = F5Settings()
    assert (f.nfe_step, f.cross_fade_duration) == (32, 0.15)


def test_load_save_and_ensure(tmp_path: Path) -> None:
    assert load_profiles(tmp_path).profiles == DEFAULT_PROFILES
    ensure_voice_data(tmp_path)
    assert (tmp_path / "data/voice_profiles.json").exists() and (tmp_path / "data/pronunciation_dict.json").exists()
    m = json.loads((tmp_path / "assets/voices/cau_vang/manifest.json").read_text())
    assert m == {"normal.wav": "", "arrogant.wav": "", "panicked.wav": ""}
    custom = VoiceProfiles(profiles=dict(DEFAULT_PROFILES))
    custom.profiles["cau_vang"] = custom.profiles["cau_vang"].model_copy(update={"edge_rate": "+1%"})
    save_profiles(tmp_path, custom)
    assert load_profiles(tmp_path).profiles["cau_vang"].edge_rate == "+1%"
    (tmp_path / "assets/voices/cau_vang/manifest.json").write_text('{"normal.wav": "keep"}')
    ensure_voice_data(tmp_path)  # never overwrites existing user data
    assert json.loads((tmp_path / "assets/voices/cau_vang/manifest.json").read_text()) == {"normal.wav": "keep"}
    assert load_profiles(tmp_path).profiles["cau_vang"].edge_rate == "+1%"


def test_apply_profiles_to_bible(proposal_html: str) -> None:
    bible = parse_proposal(proposal_html, universe_name="U", village_name="V", channel_name="C")[0]
    cv = next(c for c in bible.characters if c.id == "cau_vang")
    assert (cv.voice.rate, cv.voice.pitch, cv.voice.speed) == ("-5%", "-6Hz", 0.95)
    assert cv.voice.ref_wav == "assets/voices/cau_vang/normal.wav"
    custom = VoiceProfiles(profiles={"cau_vang": DEFAULT_PROFILES["cau_vang"].model_copy(update={"edge_rate": "+7%"})})
    out = apply_profiles_to_bible(bible, custom)
    assert next(c for c in out.characters if c.id == "cau_vang").voice.rate == "+7%"
    assert next(c for c in out.characters if c.id == "ba_tam").voice.rate == "+12%"  # untouched when not in profiles
