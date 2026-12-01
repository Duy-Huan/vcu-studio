"""Zero-token checks for rendered video: sample every clip, reject black ones, flag the ones a director should open.

Thresholds were measured on real episode clips. Good clips: brightness >= 94, palette match >= 0.96, jump between two
samples usually <= 21 (a very fast gesture reached 29, so a "hard jump" flag means look, not broken). These numbers
cannot tell whether a character kept its identity (some drifted clips still
matched the palette at 0.80-0.92), so a human or a vision model still has to look at the video.
"""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageChops, ImageStat
from pydantic import BaseModel

from vcu_studio.core.runner import CommandError, Runner
from vcu_studio.engines.asset_qc import blank_problem, palette_similarity

SAMPLE_FPS = 2
SAMPLE_WIDTH = 240
FROZEN_MAX_DIFF = 1.5  # real clips differ by 8+ grey levels between samples
JUMP_MIN_DIFF = 28.0
DRIFT_MIN_MATCH = 0.82
SILENT_DB = -50.0
RMS_KEY = "lavfi.astats.Overall.RMS_level="


class ClipQcError(Exception):
    code = "QC_FAILED"


class ClipReport(BaseModel):
    clip: str
    frames: int
    problems: list[str] = []  # broken: do not ship
    warnings: list[str] = []  # suspicious: open the strip and look


class EpisodeQc(BaseModel):
    clips: list[ClipReport]
    final_video: str | None = None
    final_audio: str | None = None

    @property
    def ok(self) -> bool:
        return not self.final_audio and not any(c.problems for c in self.clips)

    def flagged(self) -> list[str]:
        """One line per thing worth a look; clean clips are left out."""
        lines = [f"{c.clip}: {'; '.join([*c.problems, *c.warnings])}" for c in self.clips if c.problems or c.warnings]
        if self.final_audio:
            lines.append(f"{self.final_video}: {self.final_audio}")
        return lines


def failure_kind(problem: str) -> str:
    """The problem without its measurements, so two runs of the same failure compare equal."""
    return problem.split(" (")[0]


def sample_frames(clip: Path, out_dir: Path, runner: Runner) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("f_*.png"):
        old.unlink()
    pattern = str(out_dir / "f_%03d.png")
    runner.run(["ffmpeg", "-y", "-i", str(clip), "-vf", f"fps={SAMPLE_FPS},scale={SAMPLE_WIDTH}:-2", pattern])
    return sorted(out_dir.glob("f_*.png"))


def first_blank(frames: list[Path]) -> str | None:
    for number, frame in enumerate(frames):
        problem = blank_problem(frame)
        if problem:
            detail = problem.split(" (", 1)[1].rstrip(")")
            return f"blank frame ({detail}, at {number / SAMPLE_FPS:.1f}s)"
    return None


def _difference(a: Path, b: Path) -> float:
    with Image.open(a) as first, Image.open(b) as second:
        return float(ImageStat.Stat(ImageChops.difference(first.convert("L"), second.convert("L"))).mean[0])


def _warnings(frames: list[Path]) -> list[str]:
    if len(frames) < 2:
        return []
    found: list[str] = []
    diffs = [_difference(a, b) for a, b in zip(frames, frames[1:], strict=False)]
    if max(diffs) < FROZEN_MAX_DIFF:
        found.append(f"frozen picture (largest change {max(diffs):.1f})")
    if max(diffs) > JUMP_MIN_DIFF:
        at = (diffs.index(max(diffs)) + 1) / SAMPLE_FPS
        found.append(f"hard jump (change {max(diffs):.0f} at {at:.1f}s)")
    # the very first sample is often more saturated than the rest, so compare with the second one
    matches = [palette_similarity(frames[1], frame) for frame in frames[1:]]
    if min(matches) < DRIFT_MIN_MATCH:
        found.append(f"colour drift (palette match {min(matches):.2f})")
    return found


def inspect_clip(clip: Path, frames_dir: Path, runner: Runner, expected_sec: float | None = None) -> ClipReport:
    frames = sample_frames(clip, frames_dir, runner)
    if not frames:
        return ClipReport(clip=clip.name, frames=0, problems=["no frames could be read"])
    problems = [p for p in [first_blank(frames)] if p]
    if expected_sec is not None and len(frames) < int(expected_sec * SAMPLE_FPS) - 1:
        problems.append(f"clip too short (about {len(frames) / SAMPLE_FPS:.1f}s of {expected_sec:.1f}s)")
    return ClipReport(clip=clip.name, frames=len(frames), problems=problems, warnings=_warnings(frames))


def audio_problem(video: Path, runner: Runner) -> str | None:
    cmd = [
        "ffmpeg", "-i", str(video), "-vn",
        "-af", "astats=metadata=1:reset=0,ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-",
        "-f", "null", "-",
    ]  # fmt: skip
    try:
        output = runner.run(cmd)
    except CommandError as exc:
        return f"audio could not be read ({str(exc)[-120:]})"
    levels = [line.split("=", 1)[1] for line in output.splitlines() if line.startswith(RMS_KEY)]
    if not levels or float(levels[-1]) < SILENT_DB:
        return f"audio is silent (level {levels[-1] if levels else 'unknown'} dB)"
    return None


def _strip(frames: list[Path], out: Path) -> None:
    """Up to eight samples side by side."""
    picked = frames[:: max(1, -(-len(frames) // 8))]
    images = [Image.open(f).convert("RGB") for f in picked]
    sheet = Image.new("RGB", (sum(i.width for i in images), max(i.height for i in images)))
    x = 0
    for image in images:
        sheet.paste(image, (x, 0))
        x += image.width
    sheet.save(out)


def _planned_clips(out_dir: Path) -> list[tuple[Path, float | None]]:
    """The clips of the finished shot plan; while the render is still running, whatever is on disk."""
    plan = out_dir / "tmp" / "i2v.json"
    if plan.exists():
        shots = json.loads(plan.read_text(encoding="utf-8"))["shots"]
        return [(out_dir / "tmp" / "i2v" / Path(s["lip_clip"]).name, s["end"] - s["start"]) for s in shots]
    return [(clip, None) for clip in sorted((out_dir / "tmp" / "i2v").glob("seg_*.mp4"))]


def check_episode(out_dir: Path, runner: Runner) -> EpisodeQc:
    """Check every clip (and the final video if there is one) and write qc/qc_report.json plus one strip per clip."""
    clips = _planned_clips(out_dir)
    if not clips:
        raise ClipQcError(f"no clips to check under {out_dir / 'tmp' / 'i2v'}")
    qc_dir = out_dir / "qc"
    reports: list[ClipReport] = []
    for clip, expected in clips:
        frames_dir = qc_dir / "frames" / clip.stem
        reports.append(inspect_clip(clip, frames_dir, runner, expected))
        frames = sorted(frames_dir.glob("f_*.png"))
        if frames:
            _strip(frames, qc_dir / f"{clip.stem}.png")
    final = next(iter(sorted(out_dir.glob("*_final.mp4"))), None)
    report = EpisodeQc(
        clips=reports,
        final_video=final.name if final else None,
        final_audio=audio_problem(final, runner) if final else None,
    )
    qc_dir.mkdir(parents=True, exist_ok=True)
    (qc_dir / "qc_report.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return report
