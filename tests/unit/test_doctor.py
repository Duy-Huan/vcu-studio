from pathlib import Path

from vcu_studio.core.doctor import check_python, run_doctor


def test_check_python() -> None:
    assert check_python((3, 11)).level == "ok"
    assert check_python((3, 10)).level == "fail"


def test_run_doctor_levels(root: Path) -> None:
    checks = {c.name: c for c in run_doctor(root, which=lambda n: None, python_version=(3, 12))}
    assert checks["ffmpeg"].level == "warn" and checks["lore"].level == "fail"
    assert "61" in checks["duration-policy"].detail


def test_run_doctor_ok_and_bad_config(root: Path) -> None:
    (root / "data").mkdir()
    (root / "data/world_bible.json").write_text("{}")
    (root / "data/universe_state.json").write_text("{}")
    checks = {c.name: c for c in run_doctor(root, which=lambda n: f"/bin/{n}")}
    assert checks["lore"].level == "ok" and checks["ffmpeg"].level == "ok"
    (root / "config.yaml").write_text("duration:\n  min_sec: 59\n")
    checks = {c.name: c for c in run_doctor(root)}
    assert checks["duration-policy"].level == "fail"
