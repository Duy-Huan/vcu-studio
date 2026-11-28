"""Atomic file writes with rotating backups."""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path


def _rotate(backup_dir: Path, stem: str, suffix: str, keep: int) -> None:
    backups = sorted(backup_dir.glob(f"{stem}.*{suffix}"))
    for old in backups[: max(0, len(backups) - keep)]:
        old.unlink()


def atomic_write_text(path: Path, text: str, backup_dir: Path | None = None, keep: int = 5) -> None:
    """Write ``text`` to ``path`` via a temp file + ``os.replace``; back up the previous version first."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if backup_dir is not None and path.exists():
        backup_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, backup_dir / f"{path.stem}.{time.time_ns()}{path.suffix}")
        _rotate(backup_dir, path.stem, path.suffix, keep)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
