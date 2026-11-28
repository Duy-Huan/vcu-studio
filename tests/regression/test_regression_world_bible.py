"""Regression: the Vườn Cừa world bible must stay complete and atomic writes must keep backups."""

import json
from pathlib import Path

from vcu_studio.config import StudioConfig
from vcu_studio.core.lore_manager import LoreManager


def test_bible_complete_and_branded(root: Path, proposal_path: Path) -> None:
    lm = LoreManager(root)
    lm.init_from_html(proposal_path, StudioConfig())
    bible = json.loads((root / "data/world_bible.json").read_text(encoding="utf-8"))
    assert len(bible["characters"]) == 10
    assert len(bible["locations"]) == 14
    assert len(bible["phases"]) == 3
    assert len(bible["conflicts"]) == 4
    assert bible["village_name"] == "Vườn Cừa" and bible["channel_name"] == "Anh em Vườn Cừa"
    for c in bible["characters"]:
        assert c["seed_prompt"].startswith("Anthropomorphic")
    state = json.loads((root / "data/universe_state.json").read_text(encoding="utf-8"))
    assert "Vườn Cừa" in state["universe_name"]


def test_state_writes_are_atomic_with_backups(root: Path, proposal_path: Path) -> None:
    lm = LoreManager(root)
    lm.init_from_html(proposal_path, StudioConfig())
    s = lm.load_state()
    for i in range(3):
        s.active_arcs.append(f"arc {i}")
        lm.save_state(s)
    assert not list((root / "data").glob("*.tmp"))
    assert len(list((root / "data/backups").glob("universe_state*"))) >= 3
