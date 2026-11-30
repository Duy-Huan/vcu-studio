from pathlib import Path

from PIL import Image
from typer.testing import CliRunner

from vcu_studio.cli import app
from vcu_studio.core.html_parser import parse_proposal
from vcu_studio.engines import asset_qc
from vcu_studio.engines import character_model as cm
from vcu_studio.engines import scene_angles as sa
from vcu_studio.engines.image_gen import ImageRequest, build_requests, generate_assets

runner = CliRunner()


def _picture(path: Path, left: str = "red", right: str = "navy") -> Path:
    """A real-looking picture: two colour halves (so it is neither blank nor a single flat colour)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (64, 64), left)
    for x in range(32, 64):
        for y in range(64):
            img.putpixel((x, y), Image.new("RGB", (1, 1), right).getpixel((0, 0)))
    img.save(path)
    return path


def test_blank_and_palette_checks(tmp_path: Path) -> None:
    black = tmp_path / "black.png"
    Image.new("RGB", (32, 32), (0, 0, 0)).save(black)
    gray = tmp_path / "gray.png"
    Image.new("RGB", (32, 32), (120, 120, 120)).save(gray)
    master = _picture(tmp_path / "master.png")
    same = _picture(tmp_path / "same.png")
    other = _picture(tmp_path / "other.png", "yellow", "green")
    assert "blank" in (asset_qc.blank_problem(black) or "") and "blank" in (asset_qc.blank_problem(gray) or "")
    assert asset_qc.blank_problem(master) is None
    assert asset_qc.palette_similarity(master, same) == 1.0
    assert asset_qc.palette_similarity(master, other) < asset_qc.MIN_PALETTE_MATCH
    assert asset_qc.angle_problem(same, master) is None
    assert "drifted" in (asset_qc.angle_problem(other, master) or "")
    assert "blank" in (asset_qc.angle_problem(black, master) or "")


class DriftingBackend:
    """Draws a different place for the first attempts of every angle, then the right one."""

    name = "drifting"

    def __init__(self, root: Path, bad_attempts: int) -> None:
        self.root, self.bad_attempts = root, bad_attempts
        self.seeds: list[int] = []

    def generate(self, request: ImageRequest) -> Path:
        out = self.root / request.out_path
        if request.kind != "angle":
            return _picture(out)
        self.seeds.append(request.seed)
        return _picture(out, "yellow", "green") if len(self.seeds) <= self.bad_attempts else _picture(out)


def test_drifting_angle_is_rerolled_then_accepted(root: Path) -> None:
    bible = parse_proposal(
        Path("proposal-vu-tru-xom-lang.html").read_text(encoding="utf-8"),
        universe_name="U",
        village_name="V",
        channel_name="C",
    )[0]
    scenes = build_requests(bible, only="scenes", ids=["ben_song_tam_ky"])
    angles = build_requests(bible, only="angles", ids=["ben_song_tam_ky"])[:1]
    backend = DriftingBackend(root, bad_attempts=1)
    res = generate_assets(scenes + angles, backend, root)
    assert res[-1].warning is None and len(backend.seeds) == 2  # one re-roll fixed it
    assert backend.seeds[1] == backend.seeds[0] + 1000
    stubborn = DriftingBackend(root, bad_attempts=99)
    res = generate_assets(scenes + angles, stubborn, root, overwrite=True)
    assert len(stubborn.seeds) == 3 and "drifted" in (res[-1].warning or "")  # keeps the last, flags it


def test_coverage_report_and_cli(root: Path, lore) -> None:  # type: ignore[no-untyped-def]
    bible = lore.load_bible()
    empty = asset_qc.coverage_report(root, bible)
    assert not empty.complete and empty.character_images == 0 and empty.scene_images == 0
    per_char = 2 + len(cm.all_parts("x"))  # master + hero + parts
    assert empty.character_expected == len(bible.characters) * per_char
    assert empty.scene_expected == len(bible.locations) * (1 + len(sa.ANGLES))
    runner_result = runner.invoke(app, ["assets", "coverage"])
    assert runner_result.exit_code == 1 and "MISSING" in runner_result.output
    paths = [cm.master_path(c.id) for c in bible.characters] + [c.image for c in bible.characters]
    paths += [p for c in bible.characters for _, _, p in cm.all_parts(c.id)]
    for loc in bible.locations:
        paths += [loc.scene_image, *(sa.angle_path(loc.id, a) for a in sa.ANGLES)]
    for p in paths:
        _picture(root / p)
    Image.new("RGB", (16, 16), (0, 0, 0)).save(root / paths[0])  # one blank master
    partial = asset_qc.coverage_report(root, bible)
    assert partial.blank == [paths[0]] and not partial.missing and not partial.complete
    blank = runner.invoke(app, ["assets", "coverage"])
    assert blank.exit_code == 1 and "BLANK" in blank.output
    _picture(root / paths[0])
    full = runner.invoke(app, ["assets", "coverage"])
    assert full.exit_code == 0 and "characters:" in full.output and "locations:" in full.output
    assert asset_qc.coverage_report(root, bible).complete


def test_coverage_cli_needs_a_bible(root: Path) -> None:
    assert runner.invoke(app, ["assets", "coverage"]).exit_code == 1
