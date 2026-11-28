"""Real FFmpeg dry-run (CPU): proves the pipeline produces a >60s 1080x1920 video end to end."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from vcu_studio.cli import app

SAMPLE = Path(__file__).parents[1] / "fixtures" / "sample_ep01.json"
runner = CliRunner()


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg not installed")
def test_real_dry_run_render(root: Path, proposal_path: Path) -> None:
    assert runner.invoke(app, ["init", "--from-html", str(proposal_path)]).exit_code == 0
    assert runner.invoke(app, ["assets", "generate", "--only", "scenes"]).exit_code == 0
    r = runner.invoke(app, ["render", "--script", str(SAMPLE), "--dry-run"])
    assert r.exit_code == 0, r.output
    video = root / "output/ep_001/ep_001_final.mp4"
    probe = json.loads(
        subprocess.run(
            ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )
    duration = float(probe["format"]["duration"])
    assert 61.0 < duration <= 90.0
    v = next(s for s in probe["streams"] if s["codec_type"] == "video")
    assert (v["width"], v["height"], v["codec_name"]) == (1080, 1920, "h264")
    assert any(s["codec_type"] == "audio" for s in probe["streams"])
    committed = runner.invoke(app, ["lore", "commit", "--script", str(SAMPLE), "--video", str(video)])
    assert committed.exit_code == 0, committed.output
