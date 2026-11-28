"""Thin command runner (Protocol + subprocess implementation) so FFmpeg/CLI tools can be faked in tests."""

from __future__ import annotations

import subprocess
from typing import Protocol


class CommandError(Exception):
    pass


class Runner(Protocol):
    def run(self, cmd: list[str]) -> str: ...


class SubprocessRunner:
    def run(self, cmd: list[str]) -> str:
        try:
            proc = subprocess.run(cmd, check=True, capture_output=True, text=True)
        except FileNotFoundError as exc:
            raise CommandError(f"{cmd[0]} not found") from exc
        except subprocess.CalledProcessError as exc:
            raise CommandError(f"{cmd[0]} failed: {(exc.stderr or '')[-500:]}") from exc
        return proc.stdout
