import json
from pathlib import Path

from PIL import Image

from vcu_studio.engines import scene_angles as sa


def _png(path: Path, color: str = "green") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (90, 160), color).save(path)
    return path


def test_paths_and_coverage() -> None:
    assert sa.angle_path("ben_song_tam_ky", "reverse") == "assets/scenes/ben_song_tam_ky/reverse.png"
    assert sa.sheet_path("ben_song_tam_ky") == "assets/scenes/ben_song_tam_ky/sheet.png"
    assert sa.manifest_path("ben_song_tam_ky") == "assets/scenes/ben_song_tam_ky/manifest.json"
    # the wide establishing shot is the scene master itself; these are the extra camera set-ups
    assert list(sa.ANGLES) == [
        "low_angle",
        "reverse",
        "side_left",
        "side_right",
        "medium",
        "high_angle",
        "close_detail",
        "wide_dolly",
    ]
    assert all(view and view[0].islower() for view in sa.ANGLES.values())
    assert set(sa.POSES) == set(sa.ANGLES)
    assert len(set(sa.POSES.values())) == len(sa.POSES)  # eight really different camera positions
    # tea stall review 2026-11-29: a straight "back view" came out as a mirror image, "elevated" looked from the roof
    assert sa.POSES["reverse"] == "<sks> back-right quarter view eye-level shot wide shot"
    assert sa.POSES["medium"] == "<sks> front-left quarter view eye-level shot medium shot"
    assert sa.POSES["high_angle"] == "<sks> front view high-angle shot wide shot"
    assert sa.POSES["close_detail"].endswith("close-up") and sa.POSES["wide_dolly"].endswith("wide shot")


def test_every_angle_has_a_camera_move() -> None:
    assert set(sa.CAMERA_MOVES) == set(sa.ANGLES)
    for move in sa.CAMERA_MOVES.values():
        assert move.zoom_from != move.zoom_to  # always moving: push in or pull out
        assert 1.0 <= min(move.zoom_from, move.zoom_to) and max(move.zoom_from, move.zoom_to) <= 1.2
        assert 0.0 < move.focus[0] < 1.0 and 0.0 < move.focus[1] < 1.0
    assert sa.CAMERA_MOVES["reverse"].zoom_from > sa.CAMERA_MOVES["reverse"].zoom_to  # pulls back
    assert sa.CAMERA_MOVES["low_angle"].zoom_from < sa.CAMERA_MOVES["low_angle"].zoom_to  # dolly push-in
    assert sa.CAMERA_MOVES["wide_dolly"].zoom_from > sa.CAMERA_MOVES["wide_dolly"].zoom_to  # dolly out


def test_available_angles_keeps_the_canonical_order() -> None:
    have = {sa.angle_path("x", "medium"), sa.angle_path("x", "reverse")}
    assert sa.available_angles("x", lambda p: p in have) == ["reverse", "medium"]
    assert sa.available_angles("x", lambda p: False) == []


def test_sheet_and_manifest(root: Path) -> None:
    _png(root / "assets/scenes/x.png")
    for angle in list(sa.ANGLES)[:3]:
        _png(root / sa.angle_path("x", angle))
    # incomplete: no sheet yet, the manifest counts what is missing
    assert sa.compose_angle_sheet(root, "x", "assets/scenes/x.png") is None
    m = sa.write_manifest(root, "x", "assets/scenes/x.png")
    assert m["master"] == "assets/scenes/x.png" and m["missing"] == len(sa.ANGLES) - 3
    assert list(m["angles"]) == ["low_angle", "reverse", "side_left"]
    assert json.loads((root / sa.manifest_path("x")).read_text()) == m
    for angle in sa.ANGLES:
        _png(root / sa.angle_path("x", angle))
    sheet = sa.compose_angle_sheet(root, "x", "assets/scenes/x.png")
    assert sheet == root / sa.sheet_path("x")
    with Image.open(sheet) as im:
        assert im.size == (3 * 360, 3 * 640)  # master + 8 angles in a 3x3 contact sheet
    assert sa.write_manifest(root, "x", "assets/scenes/x.png")["missing"] == 0
