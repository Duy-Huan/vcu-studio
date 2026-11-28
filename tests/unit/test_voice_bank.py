import json
import logging
from pathlib import Path

import pytest

from vcu_studio.core.voice_profiles import DEFAULT_PROFILES, VoiceProfiles
from vcu_studio.engines.tts_engine import silence_wav, tone_wav
from vcu_studio.engines.voice_bank import VoiceBankError, check_voice_samples, read_manifest, resolve_voice_reference


def put(root: Path, cid: str, emotion: str, text: str = "xin chào các bạn", seconds: float = 6.0) -> None:
    d = root / "assets/voices" / cid
    d.mkdir(parents=True, exist_ok=True)
    tone_wav(d / f"{emotion}.wav", seconds)
    m = d / "manifest.json"
    data = json.loads(m.read_text()) if m.exists() else {}
    data[f"{emotion}.wav"] = text
    m.write_text(json.dumps(data))


def test_read_manifest(tmp_path: Path) -> None:
    assert read_manifest(tmp_path, "cau_vang") == {}
    d = tmp_path / "assets/voices/cau_vang"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text("{bad")
    with pytest.raises(VoiceBankError, match="manifest"):
        read_manifest(tmp_path, "cau_vang")


def test_resolve_exact_then_normal_then_none(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    assert resolve_voice_reference(tmp_path, "cau_vang", "arrogant") is None
    put(tmp_path, "cau_vang", "normal", "bình thường")
    with caplog.at_level(logging.WARNING, logger="vcu.voice"):
        s = resolve_voice_reference(tmp_path, "cau_vang", "arrogant")
    assert s is not None and s.fallback and s.emotion == "normal" and s.requested == "arrogant"
    assert s.wav == "assets/voices/cau_vang/normal.wav" and s.ref_text == "bình thường"
    assert "arrogant" in caplog.text
    put(tmp_path, "cau_vang", "arrogant", "tao giàu lắm")
    exact = resolve_voice_reference(tmp_path, "cau_vang", "arrogant")
    assert exact is not None and not exact.fallback and exact.ref_text == "tao giàu lắm"
    normal = resolve_voice_reference(tmp_path, "cau_vang", "normal")
    assert normal is not None and not normal.fallback


def test_resolve_requires_ref_text(tmp_path: Path) -> None:
    put(tmp_path, "cau_vang", "normal", text="")
    assert resolve_voice_reference(tmp_path, "cau_vang", "normal") is None


def test_check_voice_samples(tmp_path: Path) -> None:
    profiles = VoiceProfiles(profiles={"cau_vang": DEFAULT_PROFILES["cau_vang"]})
    res = {(c.emotion): c for c in check_voice_samples(tmp_path, profiles)}
    assert set(res) == {"normal", "arrogant", "panicked"} and all(c.status == "missing" for c in res.values())
    put(tmp_path, "cau_vang", "normal")
    put(tmp_path, "cau_vang", "arrogant", seconds=2.0)
    put(tmp_path, "cau_vang", "panicked", text="")
    d = tmp_path / "assets/voices/cau_vang"
    res = {c.emotion: c for c in check_voice_samples(tmp_path, profiles)}
    assert res["normal"].status == "ok" and res["normal"].problems == []
    assert res["arrogant"].status == "invalid" and any("5-10" in p for p in res["arrogant"].problems)
    assert res["panicked"].status == "invalid" and any("ref_text" in p for p in res["panicked"].problems)
    import wave

    with wave.open(str(d / "normal.wav"), "wb") as w:  # stereo 44.1k
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(b"\x00\x00" * 2 * 44100 * 6)
    bad = {c.emotion: c for c in check_voice_samples(tmp_path, profiles)}["normal"]
    assert bad.status == "invalid" and any("24" in p for p in bad.problems) and any("mono" in p for p in bad.problems)
    (d / "normal.wav").write_bytes(b"not a wav")
    corrupt = {c.emotion: c for c in check_voice_samples(tmp_path, profiles)}["normal"]
    assert corrupt.status == "invalid" and any("wav" in p for p in corrupt.problems)


def test_silence_helper_unused_here(tmp_path: Path) -> None:
    silence_wav(tmp_path / "s.wav", 0.1)
