"""Environment self-check (`vcu doctor`)."""

from __future__ import annotations

import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from vcu_studio.config import ConfigError, load_config

Level = Literal["ok", "warn", "fail"]


class Check(BaseModel):
    name: str
    level: Level
    detail: str


def check_python(version: tuple[int, int]) -> Check:
    if version >= (3, 11):
        return Check(name="python", level="ok", detail=f"{version[0]}.{version[1]}")
    return Check(name="python", level="fail", detail=f"{version[0]}.{version[1]} < 3.11")


def run_doctor(
    root: Path,
    which: Callable[[str], str | None] | None = None,
    python_version: tuple[int, int] | None = None,
) -> list[Check]:
    find = which or shutil.which
    checks = [check_python(python_version or (sys.version_info.major, sys.version_info.minor))]
    for tool, advice in (("ffmpeg", "needed for rendering"), ("nvidia-smi", "no GPU: CPU fallbacks only")):
        path = find(tool)
        checks.append(Check(name=tool, level="ok" if path else "warn", detail=path or advice))
    try:
        cfg = load_config(root)
        d = cfg.duration
        checks.append(
            Check(
                name="duration-policy",
                level="ok",
                detail=f"every video must be {d.min_sec:.0f}-{d.max_sec:.0f}s (> 60s enforced)",
            )
        )
    except ConfigError as exc:
        checks.append(Check(name="duration-policy", level="fail", detail=f"invalid config: {exc}"))
    have = (root / "data" / "world_bible.json").exists() and (root / "data" / "universe_state.json").exists()
    checks.append(
        Check(
            name="lore",
            level="ok" if have else "fail",
            detail="world bible + universe state present" if have else "run `vcu init --from-html`",
        )
    )
    return checks
