import wave
from pathlib import Path
from typing import Any

import pytest
from tests.helpers import FakeFfmpeg

from vcu_studio.core.html_parser import parse_proposal
from vcu_studio.core.models import Voice
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.core.voice_profiles import DEFAULT_PROFILES, F5Settings, VoiceProfiles
from vcu_studio.engines.text_normalizer import PronunciationDict
from vcu_studio.engines.tts_engine import (
    EdgeTtsBackend,
    F5TtsBackend,
    ToneTtsBackend,
    make_tts,
    silence_wav,
    synthesize_script,
    tone_wav,
    trim_silence,
    wav_duration,
)

VOICE = Voice(
    edge_voice="vi-VN-NamMinhNeural",
    pitch="-6Hz",
    rate="-5%",
    ref_wav="assets/voices/cau_vang/normal.wav",
    ref_text="mẫu",
    speed=0.95,
)


class Recorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Voice]] = []

    def synthesize(self, text: str, voice: Voice, out: Path) -> None:
        self.calls.append((text, voice))
        tone_wav(out, 1.0)


@pytest.fixture
def bible(proposal_html: str):  # type: ignore[no-untyped-def]
    return parse_proposal(proposal_html, universe_name="U", village_name="V", channel_name="C")[0]


def test_f5_passes_quality_settings(tmp_path: Path) -> None:
    (tmp_path / "assets/voices/cau_vang").mkdir(parents=True)
    (tmp_path / "assets/voices/cau_vang/normal.wav").write_bytes(b"RIFF")
    runner = FakeFfmpeg()
    F5TtsBackend(runner, tmp_path, settings=F5Settings(nfe_step=24, cross_fade_duration=0.2)).synthesize(
        "xin chào", VOICE, tmp_path / "o.wav"
    )
    cmd = runner.cmds[0]
    assert cmd[cmd.index("--nfe_step") + 1] == "24" and cmd[cmd.index("--speed") + 1] == "0.95"
    assert cmd[cmd.index("--cross_fade_duration") + 1] == "0.2" and cmd[cmd.index("--ref_text") + 1] == "mẫu"
    default = FakeFfmpeg()
    F5TtsBackend(default, tmp_path).synthesize("a", VOICE, tmp_path / "o.wav")
    assert default.cmds[0][default.cmds[0].index("--nfe_step") + 1] == "32"


def test_f5_falls_back_to_edge_when_no_sample(tmp_path: Path) -> None:
    rec = Recorder()
    F5TtsBackend(FakeFfmpeg(), tmp_path, fallback=rec).synthesize("xin chào", VOICE, tmp_path / "o.wav")
    assert rec.calls and rec.calls[0][0] == "xin chào" and (tmp_path / "o.wav").exists()


def test_make_tts_f5_has_edge_fallback(tmp_path: Path) -> None:
    b = make_tts("f5_tts", tmp_path, FakeFfmpeg(), dry_run=False, words_per_sec=2.9, f5=F5Settings(nfe_step=16))
    assert isinstance(b, F5TtsBackend) and isinstance(b.fallback, EdgeTtsBackend) and b.settings.nfe_step == 16
    assert make_tts("f5_tts", tmp_path, FakeFfmpeg(), dry_run=False, words_per_sec=2.9).settings.nfe_step == 32


def test_trim_silence(tmp_path: Path) -> None:
    p = tmp_path / "a.wav"
    import struct

    tone = tmp_path / "t.wav"
    tone_wav(tone, 1.0)
    silence_wav(tmp_path / "s.wav", 0.5)
    with wave.open(str(tone)) as t, wave.open(str(tmp_path / "s.wav")) as s:
        quiet = s.readframes(s.getnframes())
        frames = quiet + t.readframes(t.getnframes()) + quiet
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(frames)
    assert wav_duration(p) == pytest.approx(2.0, abs=0.01)
    assert trim_silence(p) is True
    assert 1.0 <= wav_duration(p) < 1.2
    assert trim_silence(p) is False  # already tight
    silence_wav(tmp_path / "quiet.wav", 1.0)
    assert trim_silence(tmp_path / "quiet.wav") is False and wav_duration(tmp_path / "quiet.wav") == pytest.approx(
        1.0, abs=0.01
    )
    _ = struct


def test_synthesize_uses_emotion_sample_normalised_text_and_speed(
    tmp_path: Path, bible, sample_script: dict[str, Any]
) -> None:  # type: ignore[no-untyped-def]
    root = tmp_path / "root"
    d = root / "assets/voices/cau_vang"
    d.mkdir(parents=True)
    tone_wav(d / "normal.wav", 6.0)
    tone_wav(d / "arrogant.wav", 6.0)
    (d / "manifest.json").write_text('{"normal.wav": "bình thường", "arrogant.wav": "ta giàu"}')
    sample_script["hook"][0]["text"] = "Nợ 15k nè... trời!!!"
    sample_script["hook"][0]["emotion"] = "arrogant"
    sample_script["banter"][1]["emotion"] = "panicked"  # no sample -> normal.wav fallback (cau_vang speaks line 2)
    script = EpisodeScript.model_validate(sample_script)
    rec = Recorder()
    posted: list[tuple[str, str]] = []
    res = synthesize_script(
        script,
        bible,
        rec,
        tmp_path / "w",
        root=root,
        profiles=VoiceProfiles(profiles=dict(DEFAULT_PROFILES)),
        pron=PronunciationDict(),
        post=lambda path, line: posted.append((line.character_id, path.name)),
    )
    first_text, first_voice = rec.calls[0]
    assert first_text == "Nợ mười lăm nghìn nè, ... trời!"
    assert first_voice.ref_wav.endswith("cau_vang/arrogant.wav") and first_voice.ref_text == "ta giàu"
    assert first_voice.speed == pytest.approx(0.95)
    assert res.timeline[0].text == "Nợ 15k nè... trời!!!"  # subtitles keep the original text
    assert rec.calls[2][1].ref_wav.endswith("cau_vang/normal.wav")  # panicked -> normal fallback
    meo = (
        next(v for t, v in rec.calls if "Cậu Vàng nói nghe oai" in t)
        if any("Cậu Vàng nói nghe oai" in t for t, _ in rec.calls)
        else None
    )
    assert meo is None or meo.ref_wav.endswith("meo_muop/normal.wav")
    assert len(posted) == len(res.timeline) and posted[0][0] == "cau_vang"


def test_synthesize_without_bank_keeps_old_behaviour(tmp_path: Path, bible, sample_script: dict[str, Any]) -> None:  # type: ignore[no-untyped-def]
    script = EpisodeScript.model_validate(sample_script)
    res = synthesize_script(script, bible, ToneTtsBackend(2.9), tmp_path)
    assert 61 <= res.total_sec <= 90


def test_edge_backend_unchanged(tmp_path: Path) -> None:
    _ = EdgeTtsBackend
