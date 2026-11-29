from pathlib import Path
from typing import Any

import pytest

from vcu_studio.core.html_parser import parse_proposal
from vcu_studio.core.runner import CommandError
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines import character_model as cm
from vcu_studio.engines.image_gen import keyframe_path
from vcu_studio.engines.lipsync_engine import (
    CommandLipsync,
    JoyVasaLipsync,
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


class JoyRunner(FakeRunner):
    """Mimics JoyVASA: writes '<ref>_<audio>.mp4' plus a '_temp.mp4' into the -o directory."""

    def __init__(self, fail: bool = False, write: bool = True) -> None:
        super().__init__()
        self.fail, self.write = fail, write

    def run(self, cmd: list[str]) -> str:
        super().run(cmd)
        if self.fail:
            raise CommandError("python failed: No animal face detected in the source image!")
        if self.write:
            out_dir = Path(cmd[cmd.index("-o") + 1])
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "kf_line.wav_temp.mp4").write_bytes(b"temp")
            (out_dir / "kf_line.wav.mp4").write_bytes(b"final")
        return ""


def test_joyvasa_animates_with_pasteback(tmp_path: Path) -> None:
    r = JoyRunner()
    b = JoyVasaLipsync(r, tmp_path / "tp", python="/opt/joyvasa-venv/bin/python")
    out = b.animate(tmp_path / "kf.png", tmp_path / "line.wav", tmp_path / "w" / "lip_001.mp4")
    assert out == tmp_path / "w" / "lip_001.mp4" and out.read_bytes() == b"final"
    cmd = r.cmds[0]
    assert cmd[:2] == ["/opt/joyvasa-venv/bin/python", str(tmp_path / "tp" / "JoyVASA" / "inference.py")]
    assert cmd[cmd.index("-r") + 1] == str(tmp_path / "kf.png") and cmd[cmd.index("-a") + 1] == str(
        tmp_path / "line.wav"
    )
    assert cmd[cmd.index("--animation_mode") + 1] == "animal" and cmd[cmd.index("--cfg_scale") + 1] == "2.0"
    # crop the face, animate it, then stitch it back into the full 1080x1920 keyframe
    assert {"--flag_do_crop", "--flag_stitching", "--flag_pasteback"} <= set(cmd)


def test_joyvasa_failure_falls_back_to_still(tmp_path: Path) -> None:
    b = JoyVasaLipsync(JoyRunner(fail=True), tmp_path / "tp", mode="human", cfg_scale=2.8)
    assert b.animate(tmp_path / "kf.png", tmp_path / "a.wav", tmp_path / "o.mp4") is None
    with pytest.raises(LipsyncError, match="no video"):
        JoyVasaLipsync(JoyRunner(write=False), tmp_path / "tp").animate(
            tmp_path / "kf.png", tmp_path / "a.wav", tmp_path / "o.mp4"
        )


def test_make_lipsync_joyvasa(tmp_path: Path) -> None:
    assert isinstance(make_lipsync("joyvasa", FakeRunner(), tmp_path), JoyVasaLipsync)


def test_animate_script_prefers_location_keyframe(
    tmp_path: Path, proposal_html: str, sample_script: dict[str, Any]
) -> None:
    bible = parse_proposal(proposal_html, universe_name="U", village_name="V", channel_name="C")[0]
    script = EpisodeScript.model_validate(sample_script)
    tts = synthesize_script(script, bible, ToneTtsBackend(2.9), tmp_path / "w")
    kf = tmp_path / keyframe_path(script.location_id, "cau_vang")
    kf.parent.mkdir(parents=True)
    kf.write_bytes(b"png")
    master = tmp_path / cm.master_path("meo_muop")
    master.parent.mkdir(parents=True)
    master.write_bytes(b"png")

    class Spy:
        def __init__(self) -> None:
            self.images: dict[str, Path] = {}

        def animate(self, image: Path, audio: Path, out: Path) -> Path | None:
            self.images[audio.name] = image
            return out

    spy = Spy()
    animate_script(script, tts, bible, spy, tmp_path, tmp_path / "w")
    by_char = {e.character_id: spy.images[e.wav.name] for e in tts.timeline}
    assert by_char["cau_vang"] == kf  # keyframe in this episode's location
    assert by_char["meo_muop"] == master  # no keyframe/hero yet -> the locked master
    assert by_char["ba_tam"] == tmp_path / next(
        c.image for c in bible.characters if c.id == "ba_tam"
    )  # nothing -> hero
