"""Preflight: run the next episodes through what production does, before any GPU is spent on them.

Every problem that cost GPU time in the first days (a line without an action, an unknown newcomer, a speaker outside the cast, a
hook that is too long, a `beat` that is a string) shows up here as a finding on the episode, from the story alone."""

from __future__ import annotations

import copy
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from vcu_studio.config import StudioConfig
from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.core.lore_manager import LoreManager
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines.canon_preview import pretend_canon
from vcu_studio.engines.news_scraper import is_sensitive
from vcu_studio.engines.script_builder import validate_script
from vcu_studio.factory.shots import DEFAULT_ACTION, ShotBuilder
from vcu_studio.factory.stories import StoryCatalog, StoryError

PREFLIGHT_FILE = "factory_preflight.json"
SECTIONS = ("hook", "banter", "twist", "post_credit")
HOLD_PREFIX = "preflight: "


def check_story(
    n: int, story: dict[str, Any], builder: ShotBuilder, lore: LoreManager, state: Any, cfg: StudioConfig
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """(errors, warnings) of one story, and it advances `state` (canon preview) when the story is usable."""
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    try:
        lines = [line for section in SECTIONS for line in story.get(section, [])]
        for line in lines:
            if isinstance(line.get("beat"), str):
                errors.append({"code": "BEAT_NOT_AN_OBJECT", "message": f"beat is the text {line['beat']!r}"})
            if not line.get("action") or line.get("character_id") in builder.mentioned(
                str(line.get("action") or ""), None
            ):
                warnings.append(
                    {
                        "code": "ACTION_REPLACED",
                        "message": f"{line.get('character_id')}: no or stale action, '{DEFAULT_ACTION[:20]}...' is used",
                    }
                )
        if errors:
            return errors, warnings
        script = EpisodeScript.model_validate(builder.build(copy.deepcopy(story), n))
    except Exception as exc:  # noqa: BLE001 - a story that crashes the builder is a finding, not a crash of the check
        return [*errors, {"code": "CRASH", "message": f"{type(exc).__name__}: {str(exc)[:90]}"}], warnings
    bible = lore.load_bible()
    cast = set(script.characters)
    known = {c.id for c in bible.characters}
    for _, line in script.ordered_lines():
        if line.character_id not in cast:
            errors.append({"code": "SPEAKER_NOT_IN_CAST", "message": line.character_id})
        if is_sensitive(line.text):
            errors.append({"code": "SENSITIVE_TEXT", "message": line.text[:40]})
    for cid in [
        *script.characters,
        *script.new_setup_characters,
        *script.status_updates,
        *(d.character_id for d in script.debt_changes),
    ]:
        if cid not in known:
            errors.append({"code": "UNKNOWN_CHARACTER", "message": cid})
    if script.location_id not in {loc.id for loc in bible.locations}:
        errors.append({"code": "UNKNOWN_LOCATION", "message": script.location_id})
    report = validate_script(script, bible, state, cfg.duration, cfg.finale_full_cast)
    errors.extend({"code": issue.code, "message": issue.message[:90]} for issue in report.errors)
    pretend_canon(state, n, script)
    return errors, warnings


def run(
    root: Path,
    catalog: StoryCatalog,
    cfg: StudioConfig,
    start: int | None = None,
    count: int = 40,
    now: Callable[[], float] = time.time,
) -> dict[str, Any]:
    """Check `count` episodes from `start` (default: the first not committed) and save data/factory_preflight.json."""
    lore = LoreManager(root, cfg.duration)
    state = lore.load_state()
    first = start if start is not None else state.episode_count + 1
    builder = ShotBuilder([c.model_dump() for c in lore.load_bible().characters])
    found: dict[str, Any] = {"errors": {}, "warnings": {}}
    available = set(catalog.episodes()) if _listable(catalog) else set()
    for n in range(first, first + count):
        if n not in available:
            continue
        try:
            story = catalog.load(n)
        except StoryError as exc:
            found["errors"][str(n)] = [{"code": "NO_STORY", "message": str(exc)[:90]}]
            continue
        errors, warnings = check_story(n, story, builder, lore, state, cfg)
        if errors:
            found["errors"][str(n)] = errors
        if warnings:
            found["warnings"][str(n)] = warnings
    result = {"updated": now(), "from": first, "to": first + count - 1, **found}
    atomic_write_text(root / "data" / PREFLIGHT_FILE, json.dumps(result, ensure_ascii=False, indent=1))
    return result


def _listable(catalog: StoryCatalog) -> bool:
    try:
        catalog.episodes()
    except StoryError:
        return False
    return True


def load(root: Path) -> dict[str, Any]:
    file = root / "data" / PREFLIGHT_FILE
    return dict(json.loads(file.read_text(encoding="utf-8"))) if file.exists() else {}
