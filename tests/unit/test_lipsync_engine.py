from pathlib import Path
from typing import Any

import pytest

from vcu_studio.core.html_parser import parse_proposal
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines.lipsync_engine import (
    CommandLipsync,
    LipsyncError,
    StaticZoomBackend,
    animate_script,
    make_lipsync,
)
from vcu_studio.engines.tts_engine import ToneTtsBackend, synthesize_script


class FakeRunner:
    def __init__(self) -> None:
        self.cmds: list[list[str]] = []

    def run(self, cmd: list[str]) -> str:
        self.cmds.append(cmd)
        return ""


def test_static_zoom_returns_none(tmp_path: Path) -> None:
    assert StaticZoomBackend().animate(tmp_path / "a.png", tmp_path / "a.wav", tmp_path / "o.mp4") is None


def test_command_lipsync_liveportrait(tmp_path: Path) -> None:
    r = FakeRunner()
    b = CommandLipsync("liveportrait", r, tmp_path / "tp")
    out = b.animate(tmp_path / "a.png", tmp_path / "a.wav", tmp_path / "o.mp4")
    assert out == tmp_path / "o.mp4" and "LivePortrait" in " ".join(r.cmds[0])


def test_command_lipsync_echomimic(tmp_path: Path) -> None:
    r = FakeRunner()
    CommandLipsync("echomimic", r, tmp_path / "tp").animate(tmp_path / "a.png", tmp_path / "a.wav", tmp_path / "o.mp4")
    assert "EchoMimic" in " ".join(r.cmds[0])


def test_make_lipsync(tmp_path: Path) -> None:
    r = FakeRunner()
    assert isinstance(make_lipsync("static_zoom", r, tmp_path), StaticZoomBackend)
    assert isinstance(make_lipsync("liveportrait", r, tmp_path), CommandLipsync)
    with pytest.raises(LipsyncError):
        make_lipsync("nope", r, tmp_path)


def test_animate_script(tmp_path: Path, proposal_html: str, sample_script: dict[str, Any]) -> None:
    bible = parse_proposal(proposal_html, universe_name="U", village_name="V", channel_name="C")[0]
    script = EpisodeScript.model_validate(sample_script)
    tts = synthesize_script(script, bible, ToneTtsBackend(2.9), tmp_path / "w")
    assert animate_script(script, tts, bible, StaticZoomBackend(), tmp_path, tmp_path / "w") == {}
    clips = animate_script(
        script, tts, bible, CommandLipsync("liveportrait", FakeRunner(), tmp_path), tmp_path, tmp_path / "w"
    )
    assert set(clips) == set(range(len(tts.timeline)))
