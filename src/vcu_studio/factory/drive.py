"""The Drive copy is made by a host script (the container cannot see the mount); this reads its report."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def drive_status(root: Path, now: float) -> dict[str, Any]:
    """What scripts/drive-sync.sh last reported (it runs on the host): the last episode on Drive and how stale the report is."""
    file = root / "data" / "drive_sync.json"
    if not file.exists():
        return {"known": False}
    saved = json.loads(file.read_text(encoding="utf-8"))
    age = now - float(saved["updated"])
    return {
        "known": True,
        "delivered_to": saved["delivered_to"],
        "missing": saved["missing"],
        "committed": saved["committed"],
        "age_sec": round(age),
        "late": age > 1800 or bool(saved["missing"]),
    }
