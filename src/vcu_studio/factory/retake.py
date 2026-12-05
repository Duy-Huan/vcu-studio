"""Draw one shot of an episode again (a bad keyframe) without redoing the rest.

A shot is named by its line number in the script (hook, banter, twist, post_credit in order, counted from 0) and whether it is
the line's own shot or its beat. Raising `take` gives that shot another version: the storyboard redraws only it and the
render redoes only its clips, because every other keyframe and clip is found again by its content."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.factory.episodes import committed_count, episode_dir, final_video

SECTIONS = ("hook", "banter", "twist", "post_credit")
MAX_TAKE = 4  # the original plus three retakes


class RetakeError(Exception):
    code = "RETAKE_REFUSED"


def shot_lines(script: dict[str, Any]) -> list[dict[str, Any]]:
    return [line for section in SECTIONS for line in script.get(section, [])]


def _editable_script(root: Path, episode: int) -> tuple[Path, dict[str, Any]]:
    folder = episode_dir(root, episode)
    script_file = folder / "script.json"
    if episode <= committed_count(root):
        raise RetakeError(f"episode {episode} is already committed")
    if not script_file.exists():
        raise RetakeError(f"episode {episode} has no script yet")
    if (folder / ".render.claim").exists() or (folder / ".board.claim").exists():
        raise RetakeError(f"a job is running for episode {episode}: wait for it or pause the factory first")
    return script_file, json.loads(script_file.read_text(encoding="utf-8"))


def set_action(root: Path, episode: int, line: int, action: str) -> dict[str, Any]:
    """Replace what a character does in one line (an English sentence matching the line) in the built script, before it is drawn.

    The stories branch keeps the dialogue; this only changes the derived script's `action` (and the shot's staging with it)."""
    script_file, script = _editable_script(root, episode)
    lines = shot_lines(script)
    if not 0 <= line < len(lines):
        raise RetakeError(f"line must be 0-{len(lines) - 1}")
    text = action.strip()
    if not text:
        raise RetakeError("the action is empty")
    lines[line]["action"] = text
    shot = lines[line].get("shot")
    if shot:
        shot["staging"] = text
        shot["take"] = int(shot.get("take", 1)) + 1
    atomic_write_text(script_file, json.dumps(script, ensure_ascii=False, indent=2))
    folder = episode_dir(root, episode)
    (folder / "storyboard" / "storyboard.png").unlink(missing_ok=True)
    final_video(root, episode).unlink(missing_ok=True)
    (folder / ".reviewed").unlink(missing_ok=True)
    return {"episode": episode, "line": line, "action": text}


def retake(root: Path, episode: int, line: int, part: str = "line", staging: str | None = None) -> dict[str, Any]:
    """`staging` (optional) replaces the shot's staging text, so the new take is drawn differently (what is wrong in the picture)."""
    folder = episode_dir(root, episode)
    script_file = folder / "script.json"
    if episode <= committed_count(root):
        raise RetakeError(f"episode {episode} is already committed")
    if not script_file.exists():
        raise RetakeError(f"episode {episode} has no script yet")
    if (folder / ".render.claim").exists() or (folder / ".board.claim").exists():
        raise RetakeError(f"a job is running for episode {episode}: wait for it or pause the factory first")
    script = json.loads(script_file.read_text(encoding="utf-8"))
    lines = shot_lines(script)
    if not 0 <= line < len(lines):
        raise RetakeError(f"line must be 0-{len(lines) - 1}")
    holder = lines[line] if part == "line" else lines[line].get("beat")
    if part not in ("line", "beat") or not holder or not holder.get("shot"):
        raise RetakeError(f"line {line} has no {part} shot")
    shot = holder["shot"]
    if int(shot.get("take", 1)) >= MAX_TAKE:
        raise RetakeError(f"line {line} ({part}) already has {MAX_TAKE} takes")
    if staging and staging.strip():
        shot["staging"] = staging.strip()
    shot["take"] = int(shot.get("take", 1)) + 1
    atomic_write_text(script_file, json.dumps(script, ensure_ascii=False, indent=2))
    (folder / "storyboard" / "storyboard.png").unlink(
        missing_ok=True
    )  # the storyboard is drawn again (only this shot is new)
    final_video(root, episode).unlink(missing_ok=True)
    (folder / ".hold").unlink(missing_ok=True)
    (folder / ".reviewed").unlink(missing_ok=True)  # new pictures: look again
    shutil.rmtree(folder / "qc", ignore_errors=True)
    return {
        "episode": episode,
        "line": line,
        "part": part,
        "take": shot["take"],
        "staging_changed": bool(staging and staging.strip()),
    }
