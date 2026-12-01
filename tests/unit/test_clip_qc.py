"""Zero-token render checks: sample frames of every clip, reject black ones, flag suspicious ones."""

import json
from pathlib import Path

import pytest
from PIL import Image

from vcu_studio.core.runner import CommandError
from vcu_studio.engines import clip_qc as qc


def _frame(shade: int, split: int = 32) -> Image.Image:
    """Two-tone picture; moving the split is 'motion', a very different shade is a hard jump."""
    img = Image.new("RGB", (64, 64), (shade, shade, shade))
    img.paste((220, 180, 40), (split, 0, 64, 64))
    return img


MOVING = [_frame(80, s) for s in (28, 30, 32, 34, 36, 38)]
BLUE = Image.new("RGB", (64, 64), (20, 90, 200))
BLUE.paste((240, 240, 240), (32, 0, 64, 64))  # a real picture, just a completely different palette


class FramesRunner:
    """Fake ffmpeg: writes the given frames for a sampling command, prints an RMS level for the audio command."""

    def __init__(self, frames: dict[str, list[Image.Image]] | None = None, rms: str | None = "-18.2") -> None:
        self.frames, self.rms = frames or {}, rms

    def run(self, cmd: list[str]) -> str:
        if cmd[-1].endswith("%03d.png"):
            clip = Path(cmd[cmd.index("-i") + 1]).name
            for i, img in enumerate(self.frames.get(clip, MOVING), 1):
                img.save(cmd[-1] % i)
            return ""
        if self.rms is None:
            raise CommandError("ffmpeg failed: Output file does not contain any stream")
        return f"frame:0\nlavfi.astats.Overall.RMS_level=-90.0\nframe:1\nlavfi.astats.Overall.RMS_level={self.rms}\n"


def _inspect(tmp_path: Path, frames: list[Image.Image], **kw: float) -> qc.ClipReport:
    clip = tmp_path / "seg.mp4"
    clip.write_bytes(b"v")
    return qc.inspect_clip(clip, tmp_path / "frames", FramesRunner({"seg.mp4": frames}), **kw)


def test_a_healthy_clip_is_clean(tmp_path: Path) -> None:
    report = _inspect(tmp_path, MOVING, expected_sec=3.0)
    assert report.problems == [] and report.warnings == [] and report.frames == 6


def test_one_black_frame_in_the_middle_is_a_problem(tmp_path: Path) -> None:
    report = _inspect(tmp_path, [*MOVING[:3], Image.new("RGB", (64, 64)), *MOVING[3:]])
    assert [qc.failure_kind(p) for p in report.problems] == ["blank frame"]


@pytest.mark.parametrize(
    ("frames", "word"),
    [
        ([MOVING[0]] * 6, "frozen"),
        ([*MOVING[:3], _frame(200, 4), *MOVING[3:]], "jump"),
        ([*MOVING[:5], BLUE], "drift"),
    ],
)
def test_suspicious_clips_are_flagged_not_rejected(tmp_path: Path, frames: list[Image.Image], word: str) -> None:
    report = _inspect(tmp_path, frames)
    assert report.problems == [] and any(word in w for w in report.warnings), report.warnings


def test_a_single_sample_has_nothing_to_compare(tmp_path: Path) -> None:
    assert _inspect(tmp_path, MOVING[:1]).warnings == []


def test_short_or_unreadable_clips_are_problems(tmp_path: Path) -> None:
    assert "too short" in _inspect(tmp_path, MOVING, expected_sec=8.0).problems[0]
    assert _inspect(tmp_path, []).problems == ["no frames could be read"]  # old samples must not leak in


def test_audio_must_be_audible(tmp_path: Path) -> None:
    video = tmp_path / "ep.mp4"
    assert qc.audio_problem(video, FramesRunner()) is None
    for rms in ("-inf", "-71.5"):
        assert "silent" in (qc.audio_problem(video, FramesRunner(rms=rms)) or "")
    assert "audio" in (qc.audio_problem(video, FramesRunner(rms=None)) or "")


def _episode(out: Path, names: list[str]) -> Path:
    work = out / "tmp" / "i2v"
    work.mkdir(parents=True)
    for name in names:
        (work / name).write_bytes(b"v")
    return work


def test_episode_report_checks_the_clips_in_the_shot_plan(tmp_path: Path) -> None:
    work = _episode(tmp_path, ["seg_000_a.mp4", "seg_001_b.mp4", "seg_001_old_take.mp4"])
    shots = [{"start": 0.0, "end": 3.0, "lip_clip": str(work / n)} for n in ("seg_000_a.mp4", "seg_001_b.mp4")]
    (tmp_path / "tmp" / "i2v.json").write_text(json.dumps({"shots": shots}))
    (tmp_path / "ep_final.mp4").write_bytes(b"v")
    runner = FramesRunner({"seg_001_b.mp4": [Image.new("RGB", (64, 64))] * 6}, rms="-inf")
    report = qc.check_episode(tmp_path, runner)
    assert [c.clip for c in report.clips] == ["seg_000_a.mp4", "seg_001_b.mp4"]
    assert not report.ok and report.final_audio and "silent" in report.final_audio
    assert [line.split(":")[0] for line in report.flagged()] == ["seg_001_b.mp4", "ep_final.mp4"]
    assert (tmp_path / "qc" / "seg_000_a.png").exists()  # one strip per clip for a quick look
    assert qc.EpisodeQc.model_validate_json((tmp_path / "qc" / "qc_report.json").read_text()) == report


def test_episode_report_works_while_the_render_is_still_running(tmp_path: Path) -> None:
    _episode(tmp_path, ["seg_000_a.mp4"])
    report = qc.check_episode(tmp_path, FramesRunner())
    assert report.ok and report.final_audio is None and report.flagged() == []
    unreadable = qc.check_episode(tmp_path, FramesRunner({"seg_000_a.mp4": []}))
    assert not unreadable.ok


def test_episode_report_needs_clips(tmp_path: Path) -> None:
    with pytest.raises(qc.ClipQcError, match="no clips"):
        qc.check_episode(tmp_path, FramesRunner())
