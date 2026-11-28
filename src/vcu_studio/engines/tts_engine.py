"""Text-to-speech stage: per-line synthesis, timeline building and dialogue concatenation."""

from __future__ import annotations

import asyncio
import importlib
import math
import struct
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel

from vcu_studio.core.models import Voice, WorldBible
from vcu_studio.core.runner import Runner
from vcu_studio.core.script_models import EpisodeScript, Layer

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
    def __init__(self, runner: Runner, loader: Callable[[str], Any] = importlib.import_module) -> None:
        self.runner, self.loader = runner, loader

    def synthesize(self, text: str, voice: Voice, out: Path) -> None:
        try:
            edge = self.loader("edge_tts")
        except ImportError as exc:
            raise TtsError("edge-tts is not installed (pip install 'vcu-studio[gpu]')") from exc
        out.parent.mkdir(parents=True, exist_ok=True)
        mp3 = out.with_suffix(".mp3")
        asyncio.run(edge.Communicate(text, voice.edge_voice, rate=voice.rate, pitch=voice.pitch).save(str(mp3)))
        self.runner.run(["ffmpeg", "-y", "-i", str(mp3), "-ar", str(SAMPLE_RATE), "-ac", "1", str(out)])


class F5TtsBackend:
    """F5-TTS-Vietnamese voice cloning through its CLI (verify the exact flags on `devapp`)."""

    def __init__(self, runner: Runner, root: Path) -> None:
        self.runner, self.root = runner, root

    def synthesize(self, text: str, voice: Voice, out: Path) -> None:
        ref = self.root / voice.ref_wav
        if not ref.exists():
            raise TtsError(f"reference voice sample missing: {voice.ref_wav}")
        out.parent.mkdir(parents=True, exist_ok=True)
        self.runner.run(
            [
                "f5-tts_infer-cli",
                "--ref_audio",
                str(ref),
                "--ref_text",
                "",
                "--gen_text",
                text,
                "--output_dir",
                str(out.parent),
                "--output_file",
                out.name,
            ]
        )


def make_tts(name: str, root: Path, runner: Runner, *, dry_run: bool, words_per_sec: float) -> TtsBackend:
    if dry_run:
        return ToneTtsBackend(words_per_sec)
    if name == "edge_tts":
        return EdgeTtsBackend(runner)
    if name == "f5_tts":
        return F5TtsBackend(runner, root)
    raise TtsError(f"unknown tts engine '{name}'")


# ---------------------------------------------------------------------- script
def synthesize_script(script: EpisodeScript, bible: WorldBible, backend: TtsBackend, work: Path) -> TtsResult:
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
            backend.synthesize(line.text, voices[line.character_id], wav_path)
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
            pause = int(line.pause_after_sec * SAMPLE_RATE)
            out.writeframes(b"\x00\x00" * pause)
            cursor += duration + pause / SAMPLE_RATE
    return TtsResult(timeline=timeline, dialogue_wav=dialogue, total_sec=cursor)
