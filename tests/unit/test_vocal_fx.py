from pathlib import Path
from typing import Any

import pytest
from tests.helpers import FakeFfmpeg

from vcu_studio.config import StudioConfig
from vcu_studio.core.html_parser import parse_proposal
from vcu_studio.core.script_models import DialogueLine, EpisodeScript
from vcu_studio.core.voice_profiles import DEFAULT_PROFILES, timbre_filter
from vcu_studio.core.vram_guard import NullProbe, VramGuard
from vcu_studio.engines import lipsync_engine, video_editor
from vcu_studio.engines.pipeline import Pipeline, PipelineDeps
from vcu_studio.engines.tts_engine import SAMPLE_RATE, ToneTtsBackend

BASE = (
    "highpass=f=90,equalizer=f=250:t=q:w=1.5:g=-3,equalizer=f=3200:t=q:w=1.2:g=3.5,"
    "acompressor=threshold=-18dB:ratio=3:attack=5:release=50"
)


def test_default_chain_is_phone_speaker_mastering() -> None:
    assert video_editor.build_vocal_filter_chain("cau_vang", "quan_tra_da_dau_ngo", "normal") == BASE


def test_megaphone_auto_for_truong_thon_official() -> None:
    chain = video_editor.build_vocal_filter_chain("bac_truong_thon", "cong_lang_bang_tin", "official")
    assert chain.startswith(
        BASE + ",highpass=f=500,lowpass=f=3200,acrusher=level_in=1:level_out=1:bits=12:mode=log:aa=1"
    )
    assert "aecho=0.8:0.88:60:0.35" in chain
    indoor = video_editor.build_vocal_filter_chain("bac_truong_thon", "tap_hoa_ba_tam", "official")
    assert "aecho=0.8:0.88:40:0.2" in indoor and "60:0.35" not in indoor
    assert video_editor.build_vocal_filter_chain("bac_truong_thon", "cong_lang_bang_tin", "normal") == BASE


def test_explicit_fx_and_phone_call() -> None:
    phone = video_editor.build_vocal_filter_chain("ba_tam", "tap_hoa_ba_tam", "angry", "phone_call")
    assert phone == BASE + ",highpass=f=350,lowpass=f=3000,acompressor=threshold=-16dB:ratio=4"
    assert "acrusher" in video_editor.build_vocal_filter_chain("cau_vang", "x", "normal", "megaphone")
    with pytest.raises(video_editor.EditorError, match="vocal_fx"):
        video_editor.build_vocal_filter_chain("cau_vang", "x", "normal", "robot")


def test_vocal_cmd(tmp_path: Path) -> None:
    cmd = video_editor.build_vocal_cmd(tmp_path / "a.wav", tmp_path / "b.wav", BASE)
    assert cmd[:4] == ["ffmpeg", "-y", "-i", str(tmp_path / "a.wav")] and cmd[cmd.index("-af") + 1] == BASE
    assert cmd[-1] == str(tmp_path / "b.wav")


def test_dialogue_line_vocal_fx_schema() -> None:
    assert DialogueLine(character_id="x", text="y").vocal_fx is None
    assert DialogueLine(character_id="x", text="y", vocal_fx="megaphone").vocal_fx == "megaphone"
    with pytest.raises(ValueError):
        DialogueLine(character_id="x", text="y", vocal_fx="robot")  # type: ignore[arg-type]


def test_pipeline_applies_vocal_chain_per_line(
    root: Path, proposal_html: str, sample_script: dict[str, Any], tmp_path: Path
) -> None:
    bible = parse_proposal(proposal_html, universe_name="U", village_name="V", channel_name="C")[0]
    for loc in bible.locations:
        (root / loc.scene_image).parent.mkdir(parents=True, exist_ok=True)
        (root / loc.scene_image).write_bytes(b"png")
    sample_script["characters"].append("bac_truong_thon")
    sample_script["twist"][0] = {
        "character_id": "bac_truong_thon",
        "text": "E hèm! Thông báo toàn xóm nhé các bạn ơi!",
        "pause_after_sec": 0.4,
        "emotion": "official",
    }
    sample_script["twist"][1]["vocal_fx"] = "phone_call"
    runner = FakeFfmpeg()
    deps = PipelineDeps(
        runner=runner,
        tts=ToneTtsBackend(2.9),
        lipsync=lipsync_engine.StaticZoomBackend(),
        aligner=video_editor.PassthroughAligner(),
        guard=VramGuard(NullProbe(), lambda: None),
        prefer_gpu=False,
        fast=True,
        fps=10,
    )
    Pipeline(root, StudioConfig(), bible, deps).stage_tts(EpisodeScript.model_validate(sample_script), tmp_path / "ep")
    chains = [c[c.index("-af") + 1] for c in runner.cmds if "-af" in c]
    n_lines = len(EpisodeScript.model_validate(sample_script).ordered_lines())
    assert len(chains) == n_lines and all(BASE in ch for ch in chains)  # a man's timbre filter may come first
    assert sum("acrusher" in ch for ch in chains) == 1 and sum("lowpass=f=3000" in ch for ch in chains) == 1


def test_pipeline_applies_each_characters_timbre(
    root: Path, proposal_html: str, sample_script: dict[str, Any], tmp_path: Path
) -> None:
    bible = parse_proposal(proposal_html, universe_name="U", village_name="V", channel_name="C")[0]
    runner = FakeFfmpeg()
    deps = PipelineDeps(
        runner=runner, tts=ToneTtsBackend(2.9), lipsync=lipsync_engine.StaticZoomBackend(),
        aligner=video_editor.PassthroughAligner(), guard=VramGuard(NullProbe(), lambda: None),
        prefer_gpu=False, fast=True, fps=10,
    )  # fmt: skip
    Pipeline(root, StudioConfig(), bible, deps).stage_tts(EpisodeScript.model_validate(sample_script), tmp_path)
    chains = [c[c.index("-af") + 1] for c in runner.cmds if "-af" in c]
    lines = EpisodeScript.model_validate(sample_script).ordered_lines()
    for (_, line), chain in zip(lines, chains, strict=True):
        expected = timbre_filter(DEFAULT_PROFILES[line.character_id].timbre, SAMPLE_RATE)
        assert chain.startswith(expected + ",highpass" if expected else "highpass")
