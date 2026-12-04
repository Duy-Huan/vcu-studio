from pathlib import Path
from typing import Any

from vcu_studio.core.models import Setup, UniverseState
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines.canon_preview import pretend_canon, preview_predecessors


def _state(count: int, setups: list[Setup] | None = None) -> UniverseState:
    return UniverseState(universe_name="U", episode_count=count, locations=[], characters={}, open_setups=setups or [])


def _script(sample_script: dict[str, Any], pays: str | None, new: str) -> EpisodeScript:
    return EpisodeScript.model_validate({**sample_script, "pays_off_setup_id": pays, "new_setup": new})


def _write(folder: Path, script: EpisodeScript) -> None:
    folder.mkdir(parents=True)
    (folder / "script.json").write_text(script.model_dump_json(), encoding="utf-8")


def test_pretend_canon_pays_off_and_opens_a_setup(sample_script: dict[str, Any]) -> None:
    state = _state(9, [Setup(id="setup-009", created_ep=9, text="old")])
    pretend_canon(state, 10, _script(sample_script, "setup-009", "next"))
    assert state.open_setups[0].resolved_ep == 10
    assert [s.id for s in state.open_setups] == ["setup-009", "setup-010"]
    assert state.episode_count == 10  # so the next episode is the 11th (phase finales fall on every 12th)


def test_earlier_episodes_are_applied_in_story_order(tmp_path: Path, sample_script: dict[str, Any]) -> None:
    state = _state(9, [Setup(id="setup-009", created_ep=9, text="old")])
    _write(tmp_path / "ep_010", _script(sample_script, "setup-009", "a"))
    _write(tmp_path / "ep_011", _script(sample_script, "setup-010", "b"))
    applied = preview_predecessors(state, tmp_path / "ep_012")
    assert applied == [10, 11]
    assert {s.id: s.resolved_ep for s in state.open_setups} == {"setup-009": 10, "setup-010": 11, "setup-011": None}


def test_committed_and_missing_episodes_are_skipped(tmp_path: Path, sample_script: dict[str, Any]) -> None:
    state = _state(9)
    _write(tmp_path / "ep_009", _script(sample_script, None, "already canon"))
    assert preview_predecessors(state, tmp_path / "ep_011") == []
    assert state.open_setups == []


def test_a_folder_that_is_not_an_episode_changes_nothing(tmp_path: Path) -> None:
    state = _state(1)
    assert preview_predecessors(state, tmp_path / "anywhere") == []
