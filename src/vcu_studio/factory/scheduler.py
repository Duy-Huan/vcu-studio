"""Which job goes to a free device next (pure function over the episode statuses)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from vcu_studio.factory.config import FactoryConfig
from vcu_studio.factory.episodes import EpisodeStatus

Device = Literal["gpu", "colab"]


@dataclass(frozen=True)
class Task:
    kind: Literal["board", "render"]
    episode: int


def pick(
    device: Device,
    episodes: list[EpisodeStatus],
    cfg: FactoryConfig,
    blocked: set[int],
    order: list[int] | None = None,
    pins: dict[int, str] | None = None,
) -> Task | None:
    """Storyboards are drawn ahead (at most `board_ahead` wait for a render). The Colab GPU renders first and only draws
    a storyboard when nothing is ready (it is the faster card); the local GPU keeps the storyboards coming."""
    rank = {n: i for i, n in enumerate(order or [])}  # ordered episodes first, in the order they were asked for
    pinned = pins or {}
    free = sorted(
        (e for e in episodes if e.number not in blocked and pinned.get(e.number, device) == device),
        key=lambda e: (rank.get(e.number, len(rank)), e.number),
    )
    boarded = [e for e in free if e.stage == "boarded"]
    ready = [e for e in boarded if e.approved or not cfg.review_boards]
    todo = [e for e in free if e.stage in ("queued", "scripted") and "board" not in e.claims]
    can_board = bool(todo) and len(boarded) < cfg.board_ahead
    if device == "colab" and ready:
        return Task("render", ready[0].number)
    if can_board:
        return Task("board", todo[0].number)
    return Task("render", ready[0].number) if ready else None
