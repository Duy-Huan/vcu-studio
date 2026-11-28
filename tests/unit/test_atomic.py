from pathlib import Path

from vcu_studio.core.atomic import atomic_write_text


def test_write_creates_parents_and_no_tmp(tmp_path: Path) -> None:
    target = tmp_path / "a" / "b.json"
    atomic_write_text(target, "x")
    assert target.read_text() == "x"
    assert [p.name for p in target.parent.iterdir()] == ["b.json"]


def test_first_write_makes_no_backup(tmp_path: Path) -> None:
    backups = tmp_path / "bk"
    atomic_write_text(tmp_path / "f.txt", "1", backup_dir=backups)
    assert not backups.exists() or not list(backups.iterdir())


def test_second_write_backs_up_previous(tmp_path: Path) -> None:
    backups = tmp_path / "bk"
    f = tmp_path / "f.txt"
    atomic_write_text(f, "1", backup_dir=backups)
    atomic_write_text(f, "2", backup_dir=backups)
    assert f.read_text() == "2"
    files = list(backups.iterdir())
    assert len(files) == 1 and files[0].read_text() == "1"


def test_backup_rotation_keeps_latest(tmp_path: Path) -> None:
    backups = tmp_path / "bk"
    f = tmp_path / "f.txt"
    for i in range(6):
        atomic_write_text(f, str(i), backup_dir=backups, keep=3)
    contents = sorted(p.read_text() for p in backups.iterdir())
    assert contents == ["2", "3", "4"]
