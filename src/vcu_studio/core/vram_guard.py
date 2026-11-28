"""VRAM guard for the 12GB RTX 3060: every GPU stage runs alone and always frees memory afterwards."""

from __future__ import annotations

import gc
import importlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, Protocol

STAGE_MB = {"tts": 4000, "lipsync": 9000, "whisper": 3000, "encode": 500}


class VramError(Exception):
    pass


class VramProbe(Protocol):
    def free_mb(self) -> int | None: ...


class NullProbe:
    def free_mb(self) -> int | None:
        return None


class NvmlProbe:
    def __init__(self, loader: Callable[[str], Any] = importlib.import_module) -> None:
        self._loader = loader

    def free_mb(self) -> int | None:
        try:
            nvml = self._loader("pynvml")
            nvml.nvmlInit()
            info = nvml.nvmlDeviceGetMemoryInfo(nvml.nvmlDeviceGetHandleByIndex(0))
            return int(info.free // 2**20)
        except Exception:
            return None


def default_release(loader: Callable[[str], Any] = importlib.import_module) -> Callable[[], None]:
    def release() -> None:
        gc.collect()
        try:
            loader("torch").cuda.empty_cache()
        except ImportError:
            pass

    return release


class VramGuard:
    def __init__(
        self, probe: VramProbe, release: Callable[[], None], requirements: dict[str, int] | None = None
    ) -> None:
        self.probe, self.release = probe, release
        self.requirements = STAGE_MB if requirements is None else requirements
        self.events: list[str] = []

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        self.events.append(f"enter:{name}")
        need = self.requirements.get(name, 0)
        free = self.probe.free_mb()
        if free is not None and free < need:
            self.release()
            self.events.append("release")
            free = self.probe.free_mb()
            if free is not None and free < need:
                raise VramError(f"stage '{name}' needs {need}MB free VRAM, only {free}MB available")
        try:
            yield
        finally:
            self.release()
            self.events.append(f"exit:{name}")
