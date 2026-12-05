import copy
import json
from pathlib import Path
from typing import Any

from vcu_studio.config import StudioConfig
from vcu_studio.core.lore_manager import LoreManager
from vcu_studio.factory import preflight
from vcu_studio.factory.shots import ShotBuilder
from vcu_studio.factory.stories import StoryError


def _setup(lore: LoreManager) -> tuple[ShotBuilder, Any, StudioConfig]:
    return ShotBuilder([c.model_dump() for c in lore.load_bible().characters]), lore.load_state(), StudioConfig()


def _codes(found: list[dict[str, str]]) -> set[str]:
    return {f["code"] for f in found}


def test_a_good_story_has_no_error(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    builder, state, cfg = _setup(lore)
    errors, _ = preflight.check_story(1, sample_script, builder, lore, state, cfg)
    assert errors == [] and any(s.id == "setup-001" for s in state.open_setups)  # the canon preview moved on


def test_each_known_production_failure_is_a_finding(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    builder, state, cfg = _setup(lore)

    def story(**change: Any) -> dict[str, Any]:
        return {**copy.deepcopy(sample_script), **change}

    beat = story()
    beat["banter"][0]["beat"] = "closing_poem"
    assert _codes(preflight.check_story(1, beat, builder, lore, state, cfg)[0]) == {"BEAT_NOT_AN_OBJECT"}
    outsider = story()
    outsider["banter"][0]["character_id"] = "be_na"
    assert "SPEAKER_NOT_IN_CAST" in _codes(preflight.check_story(1, outsider, builder, lore, state, cfg)[0])
    ghost = story(status_updates={"ghost": "x"})
    assert "UNKNOWN_CHARACTER" in _codes(preflight.check_story(1, ghost, builder, lore, state, cfg)[0])
    place = story(location_id="mars")
    assert "UNKNOWN_LOCATION" in _codes(preflight.check_story(1, place, builder, lore, state, cfg)[0])
    long_hook = story()
    long_hook["hook"][0]["text"] = " ".join(["từ"] * 60)
    assert "HOOK_TOO_LONG" in _codes(preflight.check_story(1, long_hook, builder, lore, state, cfg)[0])
    rude = story()
    rude["banter"][0]["text"] = "Ai giết ai mà ồn vậy?"
    assert "SENSITIVE_TEXT" in _codes(preflight.check_story(1, rude, builder, lore, state, cfg)[0])
    broken = story()
    del broken["banter"]
    crash = preflight.check_story(1, broken, builder, lore, state, cfg)[0]
    assert crash[0]["code"] == "CRASH"
    assert "BAD_SETUP" in _codes(
        preflight.check_story(1, story(pays_off_setup_id="setup-999"), builder, lore, state, cfg)[0]
    )


def test_a_missing_or_stale_action_is_only_a_warning(lore: LoreManager, sample_script: dict[str, Any]) -> None:
    builder, state, cfg = _setup(lore)
    changed = copy.deepcopy(sample_script)
    changed["banter"][0]["action"] = None
    changed["banter"][1]["action"] = f"inviting Cậu Vàng, said by {changed['banter'][1]['character_id']}"
    changed["banter"][1]["character_id"] = "cau_vang"
    _, warnings = preflight.check_story(1, changed, builder, lore, state, cfg)
    assert _codes(warnings) == {"ACTION_REPLACED"}


class Catalog:
    def __init__(self, stories: dict[int, dict[str, Any]], broken: bool = False) -> None:
        self.stories, self.broken = stories, broken

    def episodes(self) -> list[int]:
        if self.broken:
            raise StoryError("no ref")
        return sorted([*self.stories, 3])

    def load(self, episode: int) -> dict[str, Any]:
        if episode not in self.stories:
            raise StoryError(f"episode {episode} is not on the branch")
        return self.stories[episode]


def test_run_checks_the_next_episodes_and_saves_the_result(
    lore: LoreManager, root: Path, sample_script: dict[str, Any]
) -> None:
    bad = copy.deepcopy(sample_script)
    bad["location_id"] = "mars"
    for section in ("hook", "banter", "twist", "post_credit"):
        for line in sample_script[section]:
            line["action"] = "waves a paw"  # every line has an action: episode 1 has no warning
    later = copy.deepcopy(sample_script)
    later["pays_off_setup_id"] = "setup-001"  # the one episode 1 opens in the canon preview
    later["banter"][0]["action"] = None  # episode 4 has one
    result = preflight.run(
        root, Catalog({1: sample_script, 2: bad, 4: later}), StudioConfig(), count=5, now=lambda: 10.0
    )  # type: ignore[arg-type]
    assert "4" in result["warnings"] and "1" not in result["warnings"]
    assert (result["from"], result["to"], result["updated"]) == (1, 5, 10.0)
    assert list(result["errors"]) == ["2", "3"] and result["errors"]["3"][0]["code"] == "NO_STORY"
    assert preflight.load(root) == json.loads((root / "data" / "factory_preflight.json").read_text())
    assert preflight.load(root / "elsewhere") == {}
    nothing = preflight.run(root, Catalog({}, broken=True), StudioConfig(), start=1, count=2)  # type: ignore[arg-type]
    assert nothing["errors"] == {}
