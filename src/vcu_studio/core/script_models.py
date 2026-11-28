"""Episode script contract (4-layer structure: hook / banter / twist / post-credit)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from vcu_studio.core.models import DebtChange

Layer = Literal["hook", "banter", "twist", "post_credit"]
LAYERS: tuple[Layer, ...] = ("hook", "banter", "twist", "post_credit")


class DialogueLine(BaseModel):
    character_id: str
    text: str = Field(min_length=1)
    pause_after_sec: float = Field(default=0.4, ge=0.0, le=3.0)
    emotion: str = "normal"
    vocal_fx: Literal["megaphone", "phone_call"] | None = None
    action: str | None = None  # body action for image-to-video ("đập bàn đứng dậy"); default from emotion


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

    def ordered_lines(self) -> list[tuple[Layer, DialogueLine]]:
        return [(layer, line) for layer in LAYERS for line in getattr(self, layer)]

    def word_count(self) -> int:
        return sum(len(line.text.split()) for _, line in self.ordered_lines())

    def pause_total(self) -> float:
        return sum(line.pause_after_sec for _, line in self.ordered_lines())

    def layer_seconds(self, layer: Layer, words_per_sec: float) -> float:
        return float(sum(len(x.text.split()) / words_per_sec + x.pause_after_sec for x in getattr(self, layer)))
