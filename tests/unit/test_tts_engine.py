import wave
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from vcu_studio.core.html_parser import parse_proposal
from vcu_studio.core.models import Voice
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines import tts_engine
from vcu_studio.engines.tts_engine import (
    EdgeTtsBackend,
    F5TtsBackend,
    ToneTtsBackend,
    TtsError,
    make_tts,
    silence_wav,
    synthesize_script,
    tone_wav,
    wav_duration,
)


class FakeRunner:
    def __init__(self) -> None:
        self.cmds: list[list[str]] = []

    def run(self, cmd: list[str]) -> str:
        self.cmds.append(cmd)
        if cmd[0] == "ffmpeg":  # emulate the mp3 -> wav conversion
            tone_wav(Path(cmd[-1]), 1.5)
        return ""


@pytest.fixture
def bible(proposal_html: str):  # type: ignore[no-untyped-def]
    return parse_proposal(proposal_html, universe_name="U", village_name="V", channel_name="C")[0]


VOICE = Voice(edge_voice="vi-VN-NamMinhNeural", pitch="+4Hz", rate="+8%", ref_wav="assets/voices/x.wav")


def test_wav_helpers(tmp_path: Path) -> None:
    tone_wav(tmp_path / "t.wav", 2.0)
    silence_wav(tmp_path / "s.wav", 0.5)
    assert wav_duration(tmp_path / "t.wav") == pytest.approx(2.0, abs=0.01)
    assert wav_duration(tmp_path / "s.wav") == pytest.approx(0.5, abs=0.01)
    with wave.open(str(tmp_path / "t.wav")) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (24000, 1, 2)


def test_tone_backend_duration_follows_words(tmp_path: Path) -> None:
    ToneTtsBackend(words_per_sec=2.0).synthesize("một hai ba bốn", VOICE, tmp_path / "a.wav")
    assert wav_duration(tmp_path / "a.wav") == pytest.approx(2.0, abs=0.01)


def test_edge_backend(tmp_path: Path) -> None:
    saved: list[Any] = []

    class Comm:
        def __init__(self, text: str, voice: str, rate: str, pitch: str) -> None:
            saved.append((text, voice, rate, pitch))

        async def save(self, path: str) -> None:
            Path(path).write_bytes(b"mp3")

    runner = FakeRunner()
    b = EdgeTtsBackend(runner, loader=lambda n: SimpleNamespace(Communicate=Comm))
    b.synthesize("xin chào", VOICE, tmp_path / "o.wav")
    assert saved == [("xin chào", "vi-VN-NamMinhNeural", "+8%", "+4Hz")]
    assert runner.cmds[0][:3] == ["ffmpeg", "-y", "-i"] and (tmp_path / "o.wav").exists()


def test_edge_backend_missing_lib(tmp_path: Path) -> None:
    def missing(name: str) -> object:
        raise ImportError(name)

    with pytest.raises(TtsError, match="edge-tts"):
        EdgeTtsBackend(FakeRunner(), loader=missing).synthesize("x", VOICE, tmp_path / "o.wav")


def test_f5_backend(tmp_path: Path) -> None:
    runner = FakeRunner()
    b = F5TtsBackend(runner, tmp_path)
    with pytest.raises(TtsError, match="reference"):
        b.synthesize("xin chào", VOICE, tmp_path / "out" / "o.wav")
    (tmp_path / "assets/voices").mkdir(parents=True)
    (tmp_path / "assets/voices/x.wav").write_bytes(b"RIFF")
    b.synthesize("xin chào", VOICE, tmp_path / "out" / "o.wav")
    cmd = runner.cmds[0]
    assert cmd[0] == "f5-tts_infer-cli" and "xin chào" in cmd and "o.wav" in cmd


def test_make_tts(tmp_path: Path) -> None:
    r = FakeRunner()
    assert isinstance(make_tts("edge_tts", tmp_path, r, dry_run=True, words_per_sec=2.9), ToneTtsBackend)
    assert isinstance(make_tts("edge_tts", tmp_path, r, dry_run=False, words_per_sec=2.9), EdgeTtsBackend)
    assert isinstance(make_tts("f5_tts", tmp_path, r, dry_run=False, words_per_sec=2.9), F5TtsBackend)
    with pytest.raises(TtsError, match="engine"):
        make_tts("bogus", tmp_path, r, dry_run=False, words_per_sec=2.9)


def test_synthesize_script_timeline(tmp_path: Path, bible, sample_script: dict[str, Any]) -> None:  # type: ignore[no-untyped-def]
    script = EpisodeScript.model_validate(sample_script)
    res = synthesize_script(script, bible, ToneTtsBackend(2.9), tmp_path)
    n = len(script.ordered_lines())
    assert len(res.timeline) == n and res.timeline[0].start == 0.0 and res.timeline[0].layer == "hook"
    for a, b in zip(res.timeline, res.timeline[1:], strict=False):
        assert b.start == pytest.approx(a.end + script.ordered_lines()[a.index][1].pause_after_sec, abs=1e-6)
    assert res.total_sec == pytest.approx(wav_duration(res.dialogue_wav), abs=0.05)
    assert 61 <= res.total_sec <= 90
    assert all(e.wav.exists() for e in res.timeline)


def test_synthesize_unknown_speaker(tmp_path: Path, bible, sample_script: dict[str, Any]) -> None:  # type: ignore[no-untyped-def]
    sample_script["hook"][0]["character_id"] = "ghost"
    with pytest.raises(TtsError, match="ghost"):
        synthesize_script(EpisodeScript.model_validate(sample_script), bible, ToneTtsBackend(2.9), tmp_path)


def test_module_exports() -> None:
    assert tts_engine.SAMPLE_RATE == 24000


def _flaky(failures: int) -> tuple[list[int], object]:
    """edge-tts sometimes answers with no audio at all (seen 2026-11-29, even for the plain voice)."""
    calls: list[int] = []

    class Comm:
        def __init__(self, text: str, voice: str, rate: str, pitch: str) -> None:
            pass

        async def save(self, path: str) -> None:
            calls.append(1)
            if len(calls) <= failures:
                raise RuntimeError("No audio was received")
            Path(path).write_bytes(b"mp3")

    return calls, SimpleNamespace(Communicate=Comm)


def test_edge_backend_retries_an_empty_answer(tmp_path: Path) -> None:
    calls, module = _flaky(4)
    waits: list[float] = []
    backend = EdgeTtsBackend(FakeRunner(), loader=lambda n: module, sleep=waits.append)
    backend.synthesize("xin chào", VOICE, tmp_path / "o.wav")
    assert len(calls) == 5 and waits == [1.0, 2.0, 4.0, 8.0] and (tmp_path / "o.wav").exists()


def test_edge_backend_gives_up_with_a_clear_error(tmp_path: Path) -> None:
    calls, module = _flaky(99)
    waits: list[float] = []
    backend = EdgeTtsBackend(FakeRunner(), loader=lambda n: module, sleep=waits.append)
    with pytest.raises(TtsError, match="no audio after 6 attempts.*xin chào"):
        backend.synthesize("xin chào", VOICE, tmp_path / "o.wav")
    assert len(calls) == 6 and len(waits) == 5


def test_edge_backend_relaxes_pitch_then_rate_when_the_service_keeps_refusing_them(tmp_path: Path) -> None:
    asked: list[tuple[str, str]] = []

    class Comm:
        def __init__(self, text: str, voice: str, rate: str, pitch: str) -> None:
            self.settings = (rate, pitch)

        async def save(self, path: str) -> None:
            asked.append(self.settings)
            if self.settings[1] != "+0Hz":  # this voice is refused at any other pitch
                raise RuntimeError("No audio was received")
            Path(path).write_bytes(b"mp3")

    backend = EdgeTtsBackend(FakeRunner(), loader=lambda n: SimpleNamespace(Communicate=Comm), sleep=lambda s: None)
    backend.synthesize("xin chào", VOICE, tmp_path / "o.wav")
    assert asked == [("+8%", "+4Hz")] * 3 + [("+8%", "+0Hz")]  # the fourth try, with the plain pitch, gets audio
    asked.clear()
    plain = Voice(edge_voice="vi-VN-NamMinhNeural", pitch="-5Hz", rate="-4%", ref_wav="x.wav")

    class Strict(Comm):
        async def save(self, path: str) -> None:
            asked.append(self.settings)
            if self.settings != ("+0%", "+0Hz"):
                raise RuntimeError("No audio was received")
            Path(path).write_bytes(b"mp3")

    EdgeTtsBackend(FakeRunner(), loader=lambda n: SimpleNamespace(Communicate=Strict), sleep=lambda s: None).synthesize(
        "a", plain, tmp_path / "p.wav"
    )
    assert asked[-1] == ("+0%", "+0Hz") and asked[3] == ("-4%", "+0Hz")
