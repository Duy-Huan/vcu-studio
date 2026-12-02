"""Give ComfyUI's host RAM back before it runs the machine out of memory.

A ComfyUI server that swaps big models in and out keeps growing (17.9 GB after three days, the OS then killed the
render). `/free` only unloads models; the Python process keeps its memory. Only a restart returns it, and between two
graphs a restart is safe: inputs live on disk and every graph is self-contained.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

MAX_RSS_MB = 12_000  # restart above this many MB resident
LOW_AVAILABLE_MB = 4_000  # or when the machine is nearly out of memory and ComfyUI holds a real share of it
MIN_WORTH_RESTART_MB = 4_000
LOCAL_HOSTS = ("127.0.0.1", "localhost")
LOG = Path("/root/.cache/comfyui.log")


class ComfyMemoryError(Exception):
    code = "COMFY_RESTART_FAILED"


class ComfyProcess(NamedTuple):
    pid: int
    argv: list[str]
    cwd: Path


def _spawn(argv: list[str], cwd: Path) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("ab") as log:
        subprocess.Popen(
            argv, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True
        )


def _alive(url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{url}/system_stats", timeout=5):
            return True
    except OSError:
        return False


def _say(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


def _kb(path: Path, key: str) -> int:
    for line in path.read_text().splitlines():
        if line.startswith(key):
            return int(line.split()[1])
    return 0


class MemoryGuard:
    def __init__(
        self,
        url: str,
        port: int,
        proc: Path = Path("/proc"),
        kill: Callable[[int, int], None] = os.kill,
        spawn: Callable[[list[str], Path], None] = _spawn,
        alive: Callable[[str], bool] = _alive,
        sleep: Callable[[float], None] = time.sleep,
        say: Callable[[str], None] = _say,
        max_rss_mb: int = MAX_RSS_MB,
        low_available_mb: int = LOW_AVAILABLE_MB,
    ) -> None:
        self.url, self.port, self.proc = url.rstrip("/"), port, proc
        self.kill, self.spawn, self.alive, self.sleep, self.say = kill, spawn, alive, sleep, say
        self.max_rss_mb, self.low_available_mb = max_rss_mb, low_available_mb

    def find(self) -> ComfyProcess | None:
        for entry in self.proc.iterdir():
            if not entry.name.isdigit() or not (entry / "cmdline").exists():
                continue
            argv = (entry / "cmdline").read_bytes().decode(errors="replace").split("\0")
            argv = [a for a in argv if a]
            if any(a.endswith("main.py") for a in argv) and "--port" in argv and str(self.port) in argv:
                return ComfyProcess(int(entry.name), argv, (entry / "cwd").resolve())
        return None

    def resident_mb(self, pid: int) -> int:
        return _kb(self.proc / str(pid) / "status", "VmRSS:") // 1024

    def available_mb(self) -> int:
        return _kb(self.proc / "meminfo", "MemAvailable:") // 1024

    def relieve(self) -> bool:
        """Restart ComfyUI when it holds too much memory. Returns True if it was restarted."""
        found = self.find()
        if found is None:
            return False
        resident, available = self.resident_mb(found.pid), self.available_mb()
        too_big = resident > self.max_rss_mb
        squeezed = available < self.low_available_mb and resident > MIN_WORTH_RESTART_MB
        if not (too_big or squeezed):
            return False
        self.say(f"ComfyUI holds {resident} MB and {available} MB are free: restarting it to release host RAM")
        self._restart(found)
        return True

    def _restart(self, found: ComfyProcess) -> None:
        self.kill(found.pid, signal.SIGTERM)
        for _ in range(30):
            if not (self.proc / str(found.pid)).exists():
                break
            self.sleep(1)
        else:
            self.kill(found.pid, signal.SIGKILL)
            self.sleep(2)
        self.spawn(found.argv, found.cwd)
        for _ in range(120):
            self.sleep(2)
            if self.alive(self.url):
                return
        raise ComfyMemoryError(f"ComfyUI did not come back after a restart (see {LOG})")


def guard_for(url: str) -> MemoryGuard | None:
    """A guard for a ComfyUI on this machine; a remote server is not ours to restart."""
    host, _, port = url.split("://", 1)[-1].partition(":")
    if host not in LOCAL_HOSTS or not port.split("/")[0].isdigit():
        return None
    return MemoryGuard(url, int(port.split("/")[0]))
