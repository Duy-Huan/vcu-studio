"""Shared test doubles."""

from __future__ import annotations

from pathlib import Path


class FakeFfmpeg:
    """Runner that pretends to be ffmpeg/ffprobe: creates the output file and reports a fixed duration."""

    def __init__(self, duration: str = "72.5") -> None:
        self.duration = duration
        self.cmds: list[list[str]] = []

    def run(self, cmd: list[str]) -> str:
        self.cmds.append(cmd)
        if cmd[0] == "ffprobe":
            return self.duration
        if cmd[0] == "ffmpeg" and "concat" not in cmd and "lavfi" not in cmd and cmd[-1] != "-":
            Path(cmd[-1]).write_bytes(b"x")
        return ""
