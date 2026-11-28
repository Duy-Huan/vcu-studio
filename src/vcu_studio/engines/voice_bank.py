"""Multi-emotion reference bank: assets/voices/<character>/<emotion>.wav + manifest.json (ref_text)."""

from __future__ import annotations

import json
import logging
import wave
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from vcu_studio.core.voice_profiles import VoiceProfiles

log = logging.getLogger("vcu.voice")


class VoiceBankError(Exception):
    pass


class RefSample(BaseModel):
    requested: str
    emotion: str
    wav: str
    ref_text: str
    fallback: bool


class SampleCheck(BaseModel):
    character_id: str
    emotion: str
    status: Literal["ok", "missing", "invalid"]
    problems: list[str]


def _dir(root: Path, character_id: str) -> Path:
    return root / "assets" / "voices" / character_id


def read_manifest(root: Path, character_id: str) -> dict[str, str]:
    path = _dir(root, character_id) / "manifest.json"
    if not path.exists():
        return {}
    try:
        data: dict[str, str] = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise VoiceBankError(f"bad manifest for {character_id}: {exc}") from exc
    return data


def resolve_voice_reference(root: Path, character_id: str, emotion: str) -> RefSample | None:
    """emotion.wav -> normal.wav -> None (caller falls back to edge-tts)."""
    manifest = read_manifest(root, character_id)
    for candidate in (emotion, "normal"):
        name = f"{candidate}.wav"
        if (_dir(root, character_id) / name).exists() and manifest.get(name):
            if candidate != emotion:
                log.warning("voice %s: no '%s' sample, using normal.wav", character_id, emotion)
            return RefSample(
                requested=emotion,
                emotion=candidate,
                wav=f"assets/voices/{character_id}/{name}",
                ref_text=manifest[name],
                fallback=candidate != emotion,
            )
    return None


def _inspect(path: Path, ref_text: str) -> list[str]:
    try:
        with wave.open(str(path)) as w:
            rate, channels, seconds = w.getframerate(), w.getnchannels(), w.getnframes() / w.getframerate()
    except (wave.Error, EOFError):
        return ["not a valid PCM wav file"]
    problems: list[str] = []
    if rate != 24000:
        problems.append(f"sample rate {rate}Hz (need 24kHz)")
    if channels != 1:
        problems.append("must be mono")
    if not 5.0 <= seconds <= 10.0:
        problems.append(f"length {seconds:.1f}s (need 5-10s)")
    if not ref_text:
        problems.append("ref_text missing in manifest.json")
    return problems


def check_voice_samples(root: Path, profiles: VoiceProfiles) -> list[SampleCheck]:
    results: list[SampleCheck] = []
    for cid, profile in profiles.profiles.items():
        manifest = read_manifest(root, cid)
        for emotion in profile.emotions:
            path = _dir(root, cid) / f"{emotion}.wav"
            if not path.exists():
                results.append(
                    SampleCheck(
                        character_id=cid, emotion=emotion, status="missing", problems=["no sample - edge-tts fallback"]
                    )
                )
                continue
            problems = _inspect(path, manifest.get(f"{emotion}.wav", ""))
            results.append(
                SampleCheck(
                    character_id=cid, emotion=emotion, status="invalid" if problems else "ok", problems=problems
                )
            )
    return results
