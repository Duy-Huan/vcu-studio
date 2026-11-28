"""Lip-sync stage: audio-driven talking clips (JoyVASA on LivePortrait) or a static Ken Burns fallback."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Literal, Protocol

from vcu_studio.core.models import WorldBible
from vcu_studio.core.runner import CommandError, Runner
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines import character_model as cm
from vcu_studio.engines.image_gen import keyframe_path
from vcu_studio.engines.tts_engine import TtsResult


class LipsyncError(Exception):
    pass


class LipsyncBackend(Protocol):
    def animate(self, image: Path, audio: Path, out: Path) -> Path | None: ...


log = logging.getLogger("vcu.lipsync")


def _source_image(root: Path, location_id: str, character_id: str, hero: Path) -> Path:
    """The character in this episode's location, else the hero still, else the locked master."""
    for candidate in (root / keyframe_path(location_id, character_id), hero, root / cm.master_path(character_id)):
        if candidate.exists():
            return candidate
    return hero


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


JOYVASA_PYTHON = "/opt/joyvasa-venv/bin/python"  # JoyVASA pins its own torch/numpy stack: separate venv


class JoyVasaLipsync:
    """JoyVASA: audio -> facial motion -> LivePortrait (animal mode suits the anthropomorphic cast).

    The face is cropped, animated and pasted back into the full keyframe, so the clip keeps the 1080x1920 framing.
    A line whose face cannot be detected returns None and falls back to the still Ken Burns shot.
    """

    def __init__(
        self,
        runner: Runner,
        third_party: Path,
        python: str = JOYVASA_PYTHON,
        mode: Literal["animal", "human"] = "animal",
        cfg_scale: float = 2.0,
    ) -> None:
        self.runner, self.third_party, self.python = runner, third_party, python
        self.mode, self.cfg_scale = mode, cfg_scale

    def animate(self, image: Path, audio: Path, out: Path) -> Path | None:
        work = out.parent / f"{out.stem}_joyvasa"
        work.mkdir(parents=True, exist_ok=True)
        cmd = [
            self.python,
            str(self.third_party / "JoyVASA" / "inference.py"),
            "-r",
            str(image),
            "-a",
            str(audio),
            "-o",
            str(work),
            "--animation_mode",
            self.mode,
            "--cfg_scale",
            str(self.cfg_scale),
            "--flag_do_crop",
            "--flag_stitching",
            "--flag_pasteback",
        ]
        try:
            self.runner.run(cmd)
        except CommandError as exc:
            log.warning("joyvasa failed for %s, using a still shot: %s", image.name, exc)
            return None
        videos = [p for p in sorted(work.glob("*.mp4")) if not p.name.endswith("_temp.mp4")]
        if not videos:
            raise LipsyncError(f"joyvasa produced no video in {work}")
        shutil.move(str(videos[0]), out)
        return out


def make_lipsync(name: str, runner: Runner, third_party: Path) -> LipsyncBackend:
    if name == "static_zoom":
        return StaticZoomBackend()
    if name == "joyvasa":
        return JoyVasaLipsync(runner, third_party)
    if name in ("liveportrait", "echomimic"):
        return CommandLipsync(name, runner, third_party)  # type: ignore[arg-type]
    raise LipsyncError(f"unknown lipsync engine '{name}'")


def animate_script(
    script: EpisodeScript, tts: TtsResult, bible: WorldBible, backend: LipsyncBackend, root: Path, work: Path
) -> dict[int, Path]:
    heroes = {c.id: root / c.image for c in bible.characters}
    clips: dict[int, Path] = {}
    for entry in tts.timeline:
        image = _source_image(root, script.location_id, entry.character_id, heroes[entry.character_id])
        result = backend.animate(image, entry.wav, work / f"lip_{entry.index:03d}.mp4")
        if result is not None:
            clips[entry.index] = result
    return clips
