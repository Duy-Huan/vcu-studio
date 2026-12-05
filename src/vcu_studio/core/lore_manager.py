"""Long-term memory of the Vườn Cừa universe (world bible + universe state)."""

from __future__ import annotations

import json
from pathlib import Path

from vcu_studio.config import StudioConfig
from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.core.duration_policy import DurationPolicy
from vcu_studio.core.html_parser import parse_proposal
from vcu_studio.core.models import (
    CanonEvent,
    CharState,
    DebtEntry,
    EpisodeCommit,
    EpisodeSummary,
    Setup,
    UniverseState,
    WorldBible,
)

PHASE_LENGTH = 12


class LoreError(Exception):
    pass


def is_phase_finale(episode: int) -> bool:
    return episode > 0 and episode % PHASE_LENGTH == 0


def _dump(model: WorldBible | UniverseState) -> str:
    return json.dumps(model.model_dump(), ensure_ascii=False, indent=2) + "\n"


class LoreManager:
    def __init__(self, root: Path, policy: DurationPolicy | None = None) -> None:
        self.root = root
        self.policy = policy or DurationPolicy()
        self.data = root / "data"
        self.backups = self.data / "backups"
        self.bible_path = self.data / "world_bible.json"
        self.state_path = self.data / "universe_state.json"
        self.seed_path = self.data / "universe_state.seed.json"

    # -------------------------------------------------------------- init / io
    def init_from_html(
        self, html_path: Path, cfg: StudioConfig, force: bool = False
    ) -> tuple[WorldBible, UniverseState]:
        if not html_path.exists():
            raise LoreError(f"proposal HTML not found: {html_path}")
        if (self.bible_path.exists() or self.state_path.exists()) and not force:
            raise LoreError("lore files already exist; use --force to overwrite")
        bible, state = parse_proposal(
            html_path.read_text(encoding="utf-8"),
            universe_name=cfg.universe_name,
            village_name=cfg.village_name,
            channel_name=cfg.channel_name,
        )
        atomic_write_text(self.bible_path, _dump(bible), backup_dir=self.backups)
        atomic_write_text(self.seed_path, _dump(state), backup_dir=self.backups)
        self.save_state(state)
        return bible, state

    def load_bible(self) -> WorldBible:
        if not self.bible_path.exists():
            raise LoreError("world bible missing - run `vcu init --from-html ...` first")
        return WorldBible.model_validate_json(self.bible_path.read_text(encoding="utf-8"))

    def load_state(self) -> UniverseState:
        if not self.state_path.exists():
            raise LoreError("universe state missing - run `vcu init --from-html ...` first")
        return UniverseState.model_validate_json(self.state_path.read_text(encoding="utf-8"))

    def save_state(self, state: UniverseState) -> None:
        atomic_write_text(self.state_path, _dump(state), backup_dir=self.backups)

    def reset_state(self) -> UniverseState:
        if not self.seed_path.exists():
            raise LoreError("seed state missing - run `vcu init --from-html ...` first")
        state = UniverseState.model_validate_json(self.seed_path.read_text(encoding="utf-8"))
        self.save_state(state)
        return state

    # ----------------------------------------------------------------- queries
    @staticmethod
    def oldest_open_setup(state: UniverseState) -> Setup | None:
        return next((s for s in state.open_setups if s.resolved_ep is None), None)

    # ------------------------------------------------------------------ commit
    def commit_episode(self, commit: EpisodeCommit) -> UniverseState:
        """Make an episode canon. Refuses anything that violates the > 1 minute rule."""
        self.policy.check(commit.duration_sec)
        bible = self.load_bible()
        state = self.load_state()
        if commit.location_id not in {loc.id for loc in bible.locations}:
            raise LoreError(f"unknown location '{commit.location_id}'")
        referenced = [
            *commit.characters,
            *commit.new_setup_characters,
            *(d.character_id for d in commit.debt_changes),
            *commit.status_updates,
        ]
        in_bible = {c.id: c for c in bible.characters}
        for cid in referenced:
            if (
                cid not in state.characters and cid in in_bible
            ):  # a character of the bible meets the universe for the first time
                state.characters[cid] = CharState(faction=in_bible[cid].faction, debt_to_ba_tam=0)
            if cid not in state.characters:
                raise LoreError(f"unknown character '{cid}'")
        if commit.pays_off_setup_id is not None:
            target = next(
                (s for s in state.open_setups if s.id == commit.pays_off_setup_id and s.resolved_ep is None), None
            )
            if target is None:
                raise LoreError(f"setup {commit.pays_off_setup_id} is not open")

        ep = state.episode_count + 1
        state.episode_count = ep
        state.current_phase = (ep - 1) // PHASE_LENGTH + 1
        for cid in commit.characters:
            state.character_appearances[cid] = state.character_appearances.get(cid, 0) + 1
        for change in commit.debt_changes:
            char = state.characters[change.character_id]
            char.debt_to_ba_tam = max(0, (char.debt_to_ba_tam or 0) + change.delta)
            state.debt_ledger.append(
                DebtEntry(
                    episode=ep,
                    character_id=change.character_id,
                    delta=change.delta,
                    balance=char.debt_to_ba_tam,
                    note=change.note,
                )
            )
        for cid, status in commit.status_updates.items():
            state.characters[cid].status = status
        if commit.pays_off_setup_id is not None:
            for setup in state.open_setups:
                if setup.id == commit.pays_off_setup_id:
                    setup.resolved_ep = ep
        if commit.new_setup is not None:
            state.open_setups.append(
                Setup(
                    id=f"setup-{ep:03d}", created_ep=ep, text=commit.new_setup, characters=commit.new_setup_characters
                )
            )
        state.canon_events.extend(CanonEvent(episode=ep, text=t) for t in commit.canon_events)
        state.episode_history_summary.append(
            EpisodeSummary(
                episode=ep,
                title=commit.title,
                summary=commit.summary,
                characters=commit.characters,
                location_id=commit.location_id,
                easter_eggs=commit.easter_eggs,
                duration_sec=commit.duration_sec,
            )
        )
        self.save_state(state)
        return state
