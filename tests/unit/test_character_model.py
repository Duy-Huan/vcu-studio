import json
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

from vcu_studio.engines import character_model as cm
from vcu_studio.engines.character_model import CharacterLockError

NOW = datetime(2026, 11, 28, 14, 0, 0)


def _png(path: Path, size: tuple[int, int] = (90, 160), color: str = "red") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


def test_paths() -> None:
    assert cm.master_path("cau_vang") == "assets/characters/cau_vang/model/master.png"
    assert cm.part_path("cau_vang", "angle", "back") == "assets/characters/cau_vang/model/angle_back.png"
    assert cm.part_path("cau_vang", "expr", "smug") == "assets/characters/cau_vang/model/expr_smug.png"
    assert cm.sheet_path("cau_vang") == "assets/characters/cau_vang_sheet.png"
    assert cm.expressions_path("cau_vang") == "assets/characters/cau_vang_expressions.png"
    assert len(cm.ANGLES) == 8 and "back" in cm.ANGLES and "front" not in cm.ANGLES
    assert {"low_angle_body", "high_angle_body", "walk_cycle_side"} <= set(cm.ANGLES)
    assert set(cm.ANGLE_POSES) <= set(cm.ANGLES)
    assert len(cm.EXPRESSIONS) == 9 and "smug" in cm.EXPRESSIONS
    assert list(cm.FACE_ANGLES) == [
        "front",
        "three_quarter_left",
        "three_quarter_right",
        "profile_left",
        "profile_right",
    ]
    assert list(cm.VISEMES) == ["closed", "a", "o", "e"]  # mouth shapes for lip-sync
    assert cm.faces_path("cau_vang") == "assets/characters/cau_vang_faces.png"
    assert cm.manifest_path("cau_vang") == "assets/characters/cau_vang/model/manifest.json"
    assert len(cm.all_parts("cau_vang")) == 8 + 9 + 5 + 4
    assert cm.all_parts("cau_vang")[0] == (
        "angle",
        "three_quarter_left",
        cm.part_path("cau_vang", "angle", "three_quarter_left"),
    )


def test_lock_requires_master(root: Path) -> None:
    with pytest.raises(CharacterLockError, match="no master"):
        cm.lock_character(root, "cau_vang", NOW)
    assert not cm.is_locked(root, "cau_vang")


def test_lock_verify_unlock(root: Path) -> None:
    _png(root / cm.master_path("cau_vang"))
    lock = cm.lock_character(root, "cau_vang", NOW)
    assert lock.master == cm.master_path("cau_vang") and len(lock.sha256) == 64
    assert lock.locked_at == "2026-11-28T14:00:00"
    assert cm.is_locked(root, "cau_vang") and not cm.is_locked(root, "meo_muop")
    assert cm.load_locks(root)["cau_vang"] == lock
    cm.verify_lock(root, "cau_vang")  # untouched master passes
    # locking again is idempotent while the master is unchanged
    assert cm.lock_character(root, "cau_vang", datetime(2027, 1, 1)).locked_at == "2026-11-28T14:00:00"
    assert cm.unlock_character(root, "cau_vang") is True
    assert not cm.is_locked(root, "cau_vang") and cm.unlock_character(root, "cau_vang") is False


def test_tampered_master_is_rejected(root: Path) -> None:
    _png(root / cm.master_path("cau_vang"))
    cm.lock_character(root, "cau_vang", NOW)
    _png(root / cm.master_path("cau_vang"), color="blue")
    with pytest.raises(CharacterLockError, match="changed since it was locked"):
        cm.verify_lock(root, "cau_vang")
    with pytest.raises(CharacterLockError, match="changed since it was locked"):
        cm.lock_character(root, "cau_vang", NOW)
    (root / cm.master_path("cau_vang")).unlink()
    with pytest.raises(CharacterLockError, match="missing"):
        cm.verify_lock(root, "cau_vang")
    with pytest.raises(CharacterLockError, match="not locked"):
        cm.verify_lock(root, "meo_muop")


def test_compose_sheets(root: Path) -> None:
    assert cm.compose_model_sheets(root, "cau_vang") == []  # nothing yet
    _png(root / cm.master_path("cau_vang"))
    for angle in cm.ANGLES:
        _png(root / cm.part_path("cau_vang", "angle", angle), color="green")
    written = cm.compose_model_sheets(root, "cau_vang")
    assert written == [root / cm.sheet_path("cau_vang")]  # expressions still incomplete
    sheet = Image.open(written[0])
    assert sheet.size == (1080, 2880)  # master + 8 angles, 3x3
    assert sheet.getpixel((180, 320))[0] > 200  # first cell = the locked master (red)
    assert sheet.getpixel((540, 320))[1] > 100  # second cell = an angle (green)
    for expr in cm.EXPRESSIONS:
        _png(root / cm.part_path("cau_vang", "expr", expr), size=(64, 64), color="blue")
    written = cm.compose_model_sheets(root, "cau_vang")
    assert written == [root / cm.sheet_path("cau_vang"), root / cm.expressions_path("cau_vang")]
    grid = Image.open(written[1])
    assert grid.size == (1080, 1080) and grid.getpixel((900, 900))[2] > 200
    for face in cm.FACE_ANGLES:
        _png(root / cm.part_path("cau_vang", "face", face), size=(64, 64), color="yellow")
    for mouth in cm.VISEMES:
        _png(root / cm.part_path("cau_vang", "mouth", mouth), size=(64, 64), color="white")
    written = cm.compose_model_sheets(root, "cau_vang")
    assert written[-1] == root / cm.faces_path("cau_vang") and Image.open(written[-1]).size == (1080, 1080)


def test_manifest_lists_the_actor_pack(root: Path) -> None:
    _png(root / cm.master_path("cau_vang"))
    cm.lock_character(root, "cau_vang", NOW)
    _png(root / cm.part_path("cau_vang", "expr", "smug"))
    _png(root / "assets/characters/cau_vang.png")
    manifest = cm.write_manifest(root, "cau_vang")
    data = json.loads((root / cm.manifest_path("cau_vang")).read_text())
    assert data == manifest
    assert data["id"] == "cau_vang" and data["master"] == cm.master_path("cau_vang")
    assert data["locked"]["sha256"] == cm.load_locks(root)["cau_vang"].sha256
    assert data["hero"] == "assets/characters/cau_vang.png"
    assert data["expr"] == {"smug": cm.part_path("cau_vang", "expr", "smug")}  # only parts that exist
    assert data["angle"] == {} and data["face"] == {} and data["mouth"] == {}
    assert data["missing"] == 8 + 8 + 5 + 4
    (root / "assets/characters/cau_vang.png").unlink()
    cm.unlock_character(root, "cau_vang")
    later = cm.write_manifest(root, "cau_vang")
    assert later["hero"] is None and later["locked"] is None
