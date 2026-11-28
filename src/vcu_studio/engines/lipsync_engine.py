"""Lip-sync stage: static Ken Burns (no clips) or LivePortrait / EchoMimic talking-head clips."""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Protocol

from vcu_studio.core.models import WorldBible
from vcu_studio.core.runner import Runner
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines.tts_engine import TtsResult


class LipsyncError(Exception):
    pass


class LipsyncBackend(Protocol):
    def animate(self, image: Path, audio: Path, out: Path) -> Path | None: ...


class StaticZoomBackend:
    def animate(self, image: Path, audio: Path, out: Path) -> Path | None:
        return None


class CommandLipsync:
    """Runs a third-party talking-head tool from /opt/third_party (verify flags in the `vcu-studio` container)."""

    def __init__(self, tool: Literal["liveportrait", "echomimic"], runner: Runner, third_party: Path) -> None:
        self.tool, self.runner, self.third_party = tool, runner, third_party

    def animate(self, image: Path, audio: Path, out: Path) -> Path | None:
        if self.tool == "liveportrait":
            script, extra = self.third_party / "LivePortrait" / "inference.py", ["--audio", str(audio)]
        else:
            script, extra = self.third_party / "EchoMimic" / "infer_audio2vid.py", ["--audio_path", str(audio)]
        out.parent.mkdir(parents=True, exist_ok=True)
        self.runner.run(["python", str(script), "--source", str(image), *extra, "--output", str(out)])
        return out


def make_lipsync(name: str, runner: Runner, third_party: Path) -> LipsyncBackend:
    if name == "static_zoom":
        return StaticZoomBackend()
    if name in ("liveportrait", "echomimic"):
        return CommandLipsync(name, runner, third_party)  # type: ignore[arg-type]
    raise LipsyncError(f"unknown lipsync engine '{name}'")


def animate_script(
    script: EpisodeScript, tts: TtsResult, bible: WorldBible, backend: LipsyncBackend, root: Path, work: Path
) -> dict[int, Path]:
    images = {c.id: root / c.image for c in bible.characters}
    clips: dict[int, Path] = {}
    for entry in tts.timeline:
        result = backend.animate(images[entry.character_id], entry.wav, work / f"lip_{entry.index:03d}.mp4")
        if result is not None:
            clips[entry.index] = result
    return clips
