"""The stories branch (`origin/stories`) is the one source of the scripts: read it without checking it out."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from vcu_studio.core.runner import CommandError, Runner

EPISODE_FILE = re.compile(r"(?:^|/)ep_(\d{3})\.json$")


class StoryError(Exception):
    code = "STORY_NOT_FOUND"


class StoryCatalog:
    def __init__(self, runner: Runner, ref: str = "origin/stories", repo: Path | None = None) -> None:
        self.runner, self.ref = runner, ref
        self.git = ["git", "-C", str(repo)] if repo else ["git"]
        self._paths: dict[int, str] | None = None

    def paths(self) -> dict[int, str]:
        if self._paths is None:
            try:
                names = self.runner.run([*self.git, "ls-tree", "-r", "--name-only", self.ref]).split()
            except CommandError as exc:
                raise StoryError(f"cannot list {self.ref}: {exc}") from exc
            found: dict[int, str] = {}
            for name in names:
                match = EPISODE_FILE.search(name)
                if match and (int(match.group(1)) not in found or name.startswith("stories/")):
                    found[int(match.group(1))] = name
            self._paths = found
        return self._paths

    def refresh(self) -> None:
        self._paths = None

    def episodes(self) -> list[int]:
        return sorted(self.paths())

    def load(self, episode: int) -> dict[str, Any]:
        path = self.paths().get(episode)
        if path is None:
            raise StoryError(f"episode {episode} is not on {self.ref}")
        try:
            story: dict[str, Any] = json.loads(self.runner.run([*self.git, "show", f"{self.ref}:{path}"]))
        except (CommandError, ValueError) as exc:
            raise StoryError(f"cannot read {path}: {exc}") from exc
        return story
