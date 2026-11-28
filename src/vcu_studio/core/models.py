"""Pydantic data contracts: world bible, universe state, episode commit."""

from __future__ import annotations

from pydantic import BaseModel, Field

# ---------------------------------------------------------------- world bible


class Voice(BaseModel):
    edge_voice: str
    pitch: str = "+0Hz"
    rate: str = "+0%"
    ref_wav: str
    ref_text: str = ""
    speed: float = 1.0


class Character(BaseModel):
    id: str
    name: str
    species: str
    role: str
    faction: str
    faction_label: str
    look: str
    personality: str
    running_gag: str
    seed_prompt: str
    voice: Voice
    image: str


class Conflict(BaseModel):
    id: str
    title: str
    characters: list[str]
    description: str


class Location(BaseModel):
    id: str
    name: str
    frequency: float
    description: str
    scene_image: str
    character_crops: dict[str, list[int]]


class Phase(BaseModel):
    number: int
    first_episode: int
    last_episode: int
    arc_name: str
    summary: str
    finale: str


class WorldBible(BaseModel):
    universe_name: str
    village_name: str
    channel_name: str
    characters: list[Character]
    conflicts: list[Conflict]
    locations: list[Location]
    phases: list[Phase]


# ------------------------------------------------------------- universe state


class CharState(BaseModel):
    faction: str
    debt_to_ba_tam: int | None = None
    status: str = ""


class Setup(BaseModel):
    id: str
    created_ep: int
    text: str
    characters: list[str] = Field(default_factory=list)
    resolved_ep: int | None = None


class DebtEntry(BaseModel):
    episode: int
    character_id: str
    delta: int
    balance: int
    note: str = ""


class CanonEvent(BaseModel):
    episode: int
    text: str


class EpisodeSummary(BaseModel):
    episode: int
    title: str
    summary: str
    characters: list[str]
    location_id: str
    easter_eggs: list[str] = Field(default_factory=list)
    duration_sec: float


class UniverseState(BaseModel):
    universe_name: str
    current_phase: int = 1
    episode_count: int = 0
    locations: list[str]
    characters: dict[str, CharState]
    active_arcs: list[str] = Field(default_factory=list)
    episode_history_summary: list[EpisodeSummary] = Field(default_factory=list)
    canon_events: list[CanonEvent] = Field(default_factory=list)
    debt_ledger: list[DebtEntry] = Field(default_factory=list)
    open_setups: list[Setup] = Field(default_factory=list)
    character_appearances: dict[str, int] = Field(default_factory=dict)


class DebtChange(BaseModel):
    character_id: str
    delta: int
    note: str = ""


class EpisodeCommit(BaseModel):
    title: str
    summary: str
    characters: list[str]
    location_id: str
    duration_sec: float
    easter_eggs: list[str] = Field(default_factory=list)
    pays_off_setup_id: str | None = None
    new_setup: str | None = None
    new_setup_characters: list[str] = Field(default_factory=list)
    debt_changes: list[DebtChange] = Field(default_factory=list)
    status_updates: dict[str, str] = Field(default_factory=dict)
    canon_events: list[str] = Field(default_factory=list)
