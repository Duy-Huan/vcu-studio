"""Text-to-speech stage: per-line synthesis, timeline building and dialogue concatenation."""

from __future__ import annotations

import array
import asyncio
import importlib
import math
import struct
import time
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel

from vcu_studio.core.models import Voice, WorldBible
from vcu_studio.core.runner import Runner
from vcu_studio.core.script_models import DialogueLine, EpisodeScript, Layer
from vcu_studio.core.voice_profiles import F5Settings, VoiceProfiles, voice_from_profile
from vcu_studio.engines.text_normalizer import PronunciationDict, normalize_for_tts
from vcu_studio.engines.voice_bank import resolve_voice_reference

SAMPLE_RATE = 24000
_PERIOD = 100  # 240 Hz tone at 24 kHz


class TtsError(Exception):
    pass


class TimelineEntry(BaseModel):
    index: int
    layer: Layer
    character_id: str
    text: str
    start: float
    end: float
    wav: Path


class TtsResult(BaseModel):
    timeline: list[TimelineEntry]
    dialogue_wav: Path
    total_sec: float


class TtsBackend(Protocol):
    def synthesize(self, text: str, voice: Voice, out: Path) -> None: ...


# ------------------------------------------------------------------ wav helpers
def _write(path: Path, frames: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(frames)


def tone_wav(path: Path, seconds: float, amplitude: float = 0.05) -> None:
    n = int(seconds * SAMPLE_RATE)
    period = struct.pack(
        f"<{_PERIOD}h",
        *(int(amplitude * 32767 * math.sin(2 * math.pi * i / _PERIOD)) for i in range(_PERIOD)),
    )
    _write(path, period * (n // _PERIOD) + period[: 2 * (n % _PERIOD)])


def silence_wav(path: Path, seconds: float) -> None:
    _write(path, b"\x00\x00" * int(seconds * SAMPLE_RATE))


def trim_silence(path: Path, threshold: float = 0.012, pad_sec: float = 0.04) -> bool:
    """Cut leading/trailing silence so dialogue turns stay tight. Returns True when the file changed."""
    with wave.open(str(path)) as w:
        params = w.getparams()
        samples = array.array("h", w.readframes(w.getnframes()))
    limit = threshold * 32767
    loud = [i for i, v in enumerate(samples) if abs(v) > limit]
    if not loud:
        return False
    pad = int(pad_sec * params.framerate)
    start, end = max(0, loud[0] - pad), min(len(samples), loud[-1] + pad + 1)
    if start == 0 and end == len(samples):
        return False
    with wave.open(str(path), "wb") as w:
        w.setparams(params)
        w.writeframes(samples[start:end].tobytes())
    return True


def wav_duration(path: Path) -> float:
    with wave.open(str(path)) as w:
        return float(w.getnframes() / w.getframerate())


# --------------------------------------------------------------------- backends
class ToneTtsBackend:
    """Dry-run backend: a quiet tone whose length equals the estimated speaking time."""

    def __init__(self, words_per_sec: float) -> None:
        self.words_per_sec = words_per_sec

    def synthesize(self, text: str, voice: Voice, out: Path) -> None:
        tone_wav(out, len(text.split()) / self.words_per_sec)


class EdgeTtsBackend:
    ATTEMPTS = 6  # the online service intermittently answers with no audio, whatever the voice settings

    def __init__(
        self,
        runner: Runner,
        loader: Callable[[str], Any] = importlib.import_module,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.runner, self.loader, self.sleep = runner, loader, sleep

    @staticmethod
    def settings(voice: Voice, failed: int) -> tuple[str, str]:
        """The service refuses some pitch (then rate) values for some voices, always, whatever the text (seen 2026-12-05 with
        NamMinh at -5Hz): after three failures with the voice's own settings, ask for the plain pitch, then the plain voice."""
        if failed < 3:
            return voice.rate, voice.pitch
        return (voice.rate, "+0Hz") if failed < 4 else ("+0%", "+0Hz")

    def synthesize(self, text: str, voice: Voice, out: Path) -> None:
        try:
            edge = self.loader("edge_tts")
        except ImportError as exc:
            raise TtsError("edge-tts is not installed (pip install 'vcu-studio[gpu]')") from exc
        out.parent.mkdir(parents=True, exist_ok=True)
        mp3 = out.with_suffix(".mp3")
        failed = 0
        while True:
            try:
                rate, pitch = self.settings(voice, failed)
                asyncio.run(edge.Communicate(text, voice.edge_voice, rate=rate, pitch=pitch).save(str(mp3)))
                break
            except Exception as exc:  # edge-tts raises several unrelated types, network errors included
                failed += 1
                if failed == self.ATTEMPTS:
                    raise TtsError(f"edge-tts: no audio after {failed} attempts for '{text[:60]}': {exc}") from exc
                self.sleep(2.0 ** (failed - 1))
        self.runner.run(["ffmpeg", "-y", "-i", str(mp3), "-ar", str(SAMPLE_RATE), "-ac", "1", str(out)])


class F5TtsBackend:
    """F5-TTS-Vietnamese zero-shot cloning via its CLI; falls back (e.g. to edge-tts) when no sample exists."""

    def __init__(
        self, runner: Runner, root: Path, fallback: TtsBackend | None = None, settings: F5Settings | None = None
    ) -> None:
        self.runner, self.root, self.fallback = runner, root, fallback
        self.settings = settings or F5Settings()

    def synthesize(self, text: str, voice: Voice, out: Path) -> None:
        ref = self.root / voice.ref_wav
        if not ref.exists():
            if self.fallback is not None:
                self.fallback.synthesize(text, voice, out)
                return
            raise TtsError(f"reference voice sample missing: {voice.ref_wav}")
        out.parent.mkdir(parents=True, exist_ok=True)
        self.runner.run(
            [
                "f5-tts_infer-cli",
                "--ref_audio",
                str(ref),
                "--ref_text",
                voice.ref_text,
                "--gen_text",
                text,
                "--nfe_step",
                str(self.settings.nfe_step),
                "--speed",
                str(voice.speed),
                "--cross_fade_duration",
                str(self.settings.cross_fade_duration),
                "--output_dir",
                str(out.parent),
                "--output_file",
                out.name,
            ]
        )


def make_tts(
    name: str, root: Path, runner: Runner, *, dry_run: bool, words_per_sec: float, f5: F5Settings | None = None
) -> TtsBackend:
    if dry_run:
        return ToneTtsBackend(words_per_sec)
    if name == "edge_tts":
        return EdgeTtsBackend(runner)
    if name == "f5_tts":
        return F5TtsBackend(runner, root, fallback=EdgeTtsBackend(runner), settings=f5)
    raise TtsError(f"unknown tts engine '{name}'")


# ---------------------------------------------------------------------- script
def _line_voice(
    base: Voice, character_id: str, emotion: str, root: Path | None, profiles: VoiceProfiles | None
) -> Voice:
    voice = (
        voice_from_profile(profiles.profiles[character_id]) if profiles and character_id in profiles.profiles else base
    )
    sample = resolve_voice_reference(root, character_id, emotion) if root is not None else None
    if sample is not None:
        voice = voice.model_copy(update={"ref_wav": sample.wav, "ref_text": sample.ref_text})
    return voice


def synthesize_script(
    script: EpisodeScript,
    bible: WorldBible,
    backend: TtsBackend,
    work: Path,
    *,
    root: Path | None = None,
    profiles: VoiceProfiles | None = None,
    pron: PronunciationDict | None = None,
    post: Callable[[Path, DialogueLine], None] | None = None,
) -> TtsResult:
    """Normalise -> synthesise (emotion-aware) -> trim -> optional vocal post-process -> concatenate."""
    voices = {c.id: c.voice for c in bible.characters}
    work.mkdir(parents=True, exist_ok=True)
    dialogue = work / "dialogue.wav"
    timeline: list[TimelineEntry] = []
    cursor = 0.0
    with wave.open(str(dialogue), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SAMPLE_RATE)
        for index, (layer, line) in enumerate(script.ordered_lines()):
            if line.character_id not in voices:
                raise TtsError(f"no voice for '{line.character_id}'")
            wav_path = work / f"line_{index:03d}.wav"
            voice = _line_voice(voices[line.character_id], line.character_id, line.emotion, root, profiles)
            backend.synthesize(normalize_for_tts(line.text, line.character_id, pron), voice, wav_path)
            trim_silence(wav_path)
            if post is not None:
                post(wav_path, line)
            with wave.open(str(wav_path)) as src:
                frames = src.readframes(src.getnframes())
            duration = len(frames) / 2 / SAMPLE_RATE
            out.writeframes(frames)
            timeline.append(
                TimelineEntry(
                    index=index,
                    layer=layer,
                    character_id=line.character_id,
                    text=line.text,
                    start=cursor,
                    end=cursor + duration,
                    wav=wav_path,
                )
            )
            pause = int((line.pause_after_sec + line.beat_seconds()) * SAMPLE_RATE)
            out.writeframes(b"\x00\x00" * pause)
            cursor += duration + pause / SAMPLE_RATE
    return TtsResult(timeline=timeline, dialogue_wav=dialogue, total_sec=cursor)
