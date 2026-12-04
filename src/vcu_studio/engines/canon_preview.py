"""Treat the episodes built before this one as canon, so a later episode can be prepared while they still render.

Parallel production (local GPU and Colab each on a different episode) needs the storyboard of episode N+1 before
episode N has a video to commit to the lore. The setups an earlier episode opens or pays off are applied in memory
only; the real lore is still written by `vcu lore commit` once the video exists.
"""

from __future__ import annotations

import re
from pathlib import Path

from vcu_studio.core.models import Setup, UniverseState
from vcu_studio.core.script_models import EpisodeScript


def pretend_canon(state: UniverseState, episode: int, script: EpisodeScript) -> None:
    """Apply the setups of an episode in memory, so the next one validates as it will after the real lore commit."""
    for setup in state.open_setups:
        if setup.id == script.pays_off_setup_id:
            setup.resolved_ep = episode
    state.open_setups.append(Setup(id=f"setup-{episode:03d}", created_ep=episode, text=script.new_setup, characters=[]))
    state.episode_count = max(state.episode_count, episode)  # the next episode is episode+1 (phase finales count on it)


def preview_predecessors(state: UniverseState, out_dir: Path) -> list[int]:
    """Apply, in story order, every uncommitted earlier episode that has a script next to `out_dir`.

    Returns the episode numbers it applied (the folder names are `ep_NNN`)."""
    match = re.fullmatch(r"ep_(\d+)", out_dir.name)
    if not match:
        return []
    applied: list[int] = []
    for number in range(state.episode_count + 1, int(match.group(1))):
        file = out_dir.parent / f"ep_{number:03d}" / "script.json"
        if file.exists():
            pretend_canon(state, number, EpisodeScript.model_validate_json(file.read_text(encoding="utf-8")))
            applied.append(number)
    return applied
