"""Episode script contract (4-layer structure: hook / banter / twist / post-credit)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from vcu_studio.core.models import DebtChange

Layer = Literal["hook", "banter", "twist", "post_credit"]
LAYERS: tuple[Layer, ...] = ("hook", "banter", "twist", "post_credit")
CameraAngle = Literal[
    "low_angle", "reverse", "side_left", "side_right", "medium", "high_angle", "close_detail", "wide_dolly"
]


class CameraShot(BaseModel):
    """One film shot of the storyboard: who is in frame (left to right), where, how it is framed and staged."""

    characters: list[str] = Field(min_length=1, max_length=3)
    staging: str = Field(min_length=1)  # blocking, props and acting in English
    framing: Literal["wide", "two_shot", "medium", "close_up", "over_shoulder"] = "medium"
    location: str | None = None  # None = the episode's main location
    angle: CameraAngle | None = None  # which angle asset of that location is behind them
    take: int = Field(default=0, ge=0)  # bump to ask for another version of this picture

    @field_validator("characters")
    @classmethod
    def _each_once(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("a character appears twice in the same shot")
        return value


class ActionBeat(BaseModel):
    """A short non-verbal shot right after a line, so the story moves (a chair snaps, someone storms in)."""

    description: str = Field(min_length=1)  # what happens, in English: the video model follows it best
    seconds: float = Field(default=3.0, ge=2.0, le=6.0)
    angle: CameraAngle | None = None  # None = main camera
    shot: CameraShot | None = None


class DialogueLine(BaseModel):
    character_id: str
    text: str = Field(min_length=1)
    pause_after_sec: float = Field(default=0.4, ge=0.0, le=3.0)
    emotion: str = "normal"
    vocal_fx: Literal["megaphone", "phone_call"] | None = None
    action: str | None = None  # body action for image-to-video ("đập bàn đứng dậy"); default from emotion
    angle: CameraAngle | None = None  # optional camera angle switch for this spoken turn
    beat: ActionBeat | None = None
    shot: CameraShot | None = None  # storyboard shot of this line (film style)
    # What each listener does during this line (character id -> English), written for the story, not rotated.
    reactions: dict[str, str] = Field(default_factory=dict)

    def beat_seconds(self) -> float:
        return self.beat.seconds if self.beat else 0.0


class EpisodeScript(BaseModel):
    title: str
    topic: str
    summary: str
    location_id: str
    characters: list[str]
    hook: list[DialogueLine]
    banter: list[DialogueLine]
    twist: list[DialogueLine]
    post_credit: list[DialogueLine]
    easter_eggs: list[str] = Field(default_factory=list)
    pays_off_setup_id: str | None = None
    new_setup: str = Field(min_length=1)
    new_setup_characters: list[str] = Field(default_factory=list)
    debt_changes: list[DebtChange] = Field(default_factory=list)
    status_updates: dict[str, str] = Field(default_factory=dict)
    canon_events: list[str] = Field(default_factory=list)
    hashtags: list[str] = Field(default_factory=list)
    caption: str = ""
    sources: list[str] = Field(default_factory=list)  # official news article URLs the satire is built on
    fact_basis: str = ""  # the real fact (numbers, dates) taken from those articles
    # Optional per-character wardrobe overlay overrides (character_id -> overlay_id or "none"); active from ep 3+.
    wardrobe_overrides: dict[str, str] = Field(default_factory=dict)

    def ordered_lines(self) -> list[tuple[Layer, DialogueLine]]:
        return [(layer, line) for layer in LAYERS for line in getattr(self, layer)]

    def word_count(self) -> int:
        return sum(len(line.text.split()) for _, line in self.ordered_lines())

    def pause_total(self) -> float:
        return sum(line.pause_after_sec + line.beat_seconds() for _, line in self.ordered_lines())

    def layer_seconds(self, layer: Layer, words_per_sec: float) -> float:
        return float(
            sum(
                len(x.text.split()) / words_per_sec + x.pause_after_sec + x.beat_seconds() for x in getattr(self, layer)
            )
        )
