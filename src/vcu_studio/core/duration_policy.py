"""Single source of truth for the "every video is longer than one minute" rule."""

from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

HARD_MIN_FLOOR = 60.0  # an episode must be strictly longer than this, whatever the config says


class DurationError(Exception):
    """Raised when a script/video falls outside the allowed duration window."""

    def __init__(self, code: str, seconds: float, message: str, words_delta: int) -> None:
        super().__init__(message)
        self.code = code
        self.seconds = seconds
        self.words_delta = words_delta


class DurationPolicy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    min_sec: float = Field(default=61.0, gt=HARD_MIN_FLOOR)
    max_sec: float = 90.0
    target_min_sec: float = 68.0
    target_max_sec: float = 78.0
    words_per_sec: float = Field(default=2.9, gt=0)
    safety_margin_sec: float = 3.0
    extension_margin_sec: float = 0.5

    @model_validator(mode="after")
    def _check_window(self) -> DurationPolicy:
        if self.max_sec - self.min_sec < 2 * self.safety_margin_sec:
            raise ValueError("max_sec must exceed min_sec by at least 2x safety margin")
        if not (self.min_sec <= self.target_min_sec < self.target_max_sec <= self.max_sec):
            raise ValueError("target window must satisfy min <= target_min < target_max <= max")
        return self

    def word_range(self) -> tuple[int, int]:
        lo = math.ceil((self.min_sec + self.safety_margin_sec) * self.words_per_sec)
        hi = math.floor((self.max_sec - self.safety_margin_sec) * self.words_per_sec)
        return lo, hi

    def estimate_seconds(self, word_count: int, pause_total: float = 0.0) -> float:
        return word_count / self.words_per_sec + pause_total

    def classify(self, seconds: float) -> Literal["ok", "too_short", "too_long"]:
        if seconds < self.min_sec:
            return "too_short"
        if seconds > self.max_sec:
            return "too_long"
        return "ok"

    def check(self, seconds: float) -> None:
        verdict = self.classify(seconds)
        if verdict == "too_short":
            delta = math.ceil((self.min_sec - seconds) * self.words_per_sec)
            raise DurationError(
                "DURATION_TOO_SHORT",
                seconds,
                f"duration {seconds:.1f}s is shorter than the {self.min_sec:.0f}s minimum "
                f"(every video must be longer than 1 minute); add ~{delta} words",
                delta,
            )
        if verdict == "too_long":
            delta = math.ceil((seconds - self.max_sec) * self.words_per_sec)
            raise DurationError(
                "DURATION_TOO_LONG",
                seconds,
                f"duration {seconds:.1f}s exceeds the {self.max_sec:.0f}s maximum; cut ~{delta} words",
                delta,
            )

    def extension_needed(self, seconds: float) -> float:
        return max(0.0, self.min_sec + self.extension_margin_sec - seconds)
