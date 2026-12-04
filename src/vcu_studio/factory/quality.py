"""Quality gate: decide from the QC report whether a finished episode may go on, or waits for a person."""

from __future__ import annotations

import json
from pathlib import Path

from vcu_studio.core.duration_policy import DurationPolicy
from vcu_studio.factory.config import FactoryConfig


def judge(
    report_file: Path, duration_sec: float | None, policy: DurationPolicy, cfg: FactoryConfig, reviewed: bool = False
) -> list[str]:
    """Reasons to hold the episode (empty = good enough to deliver). A reviewed episode (a person or an AI looked at the flagged
    clips and released it) is only held for its duration."""
    reasons: list[str] = []
    if duration_sec is None or not (policy.min_sec <= duration_sec <= policy.max_sec):
        reasons.append(f"duration {duration_sec} s is outside {policy.min_sec:.0f}-{policy.max_sec:.0f} s")
    if reviewed:
        return reasons
    if not report_file.exists():
        return [*reasons, "no QC report"]
    clips = json.loads(report_file.read_text(encoding="utf-8")).get("clips", [])
    broken = [c["clip"] for c in clips if c.get("problems")]
    odd = [c["clip"] for c in clips if c.get("warnings") and not c.get("problems")]
    if len(broken) > cfg.qc_max_problem_clips:
        reasons.append(f"{len(broken)} broken clip(s): {', '.join(broken)}")
    if len(odd) > cfg.qc_max_warning_clips:
        reasons.append(f"{len(odd)} clips to look at: {', '.join(odd)}")
    return reasons
