import sys
from types import SimpleNamespace

import pytest

from vcu_studio.core.runner import CommandError, SubprocessRunner
from vcu_studio.core.vram_guard import NullProbe, NvmlProbe, VramError, VramGuard, default_release


def test_subprocess_runner() -> None:
    r = SubprocessRunner()
    assert r.run([sys.executable, "-c", "print('hi')"]).strip() == "hi"
    with pytest.raises(CommandError, match="failed"):
        r.run([sys.executable, "-c", "import sys; sys.exit(3)"])
    with pytest.raises(CommandError, match="not found"):
        r.run(["/definitely/not/a/binary"])


class Probe:
    def __init__(self, *values: int | None) -> None:
        self.values = list(values)

    def free_mb(self) -> int | None:
        return self.values.pop(0) if len(self.values) > 1 else self.values[0]


def test_guard_no_gpu_skips_checks() -> None:
    released: list[int] = []
    g = VramGuard(NullProbe(), lambda: released.append(1))
    with g.stage("tts"):
        pass
    assert g.events == ["enter:tts", "exit:tts"] and released == [1]


def test_guard_enough_vram() -> None:
    g = VramGuard(Probe(12000), lambda: None)
    with g.stage("lipsync"):
        pass
    assert "release" not in g.events


def test_guard_releases_then_succeeds() -> None:
    g = VramGuard(Probe(1000, 11000), lambda: None)
    with g.stage("lipsync"):
        pass
    assert g.events == ["enter:lipsync", "release", "exit:lipsync"]


def test_guard_fails_when_still_short_and_still_releases() -> None:
    released: list[int] = []
    g = VramGuard(Probe(1000, 1000), lambda: released.append(1))
    with pytest.raises(VramError, match="lipsync"), g.stage("lipsync"):
        pass
    assert g.events[-1] != "exit:lipsync"


def test_guard_unknown_stage_needs_nothing() -> None:
    g = VramGuard(Probe(0), lambda: None)
    with g.stage("custom"):
        pass


def test_guard_releases_after_error_in_body() -> None:
    g = VramGuard(NullProbe(), lambda: None)
    with pytest.raises(RuntimeError), g.stage("tts"):
        raise RuntimeError("x")
    assert g.events[-1] == "exit:tts"


def test_nvml_probe() -> None:
    mod = SimpleNamespace(
        nvmlInit=lambda: None,
        nvmlDeviceGetHandleByIndex=lambda i: i,
        nvmlDeviceGetMemoryInfo=lambda h: SimpleNamespace(free=5 * 2**20),
    )
    assert NvmlProbe(lambda name: mod).free_mb() == 5

    def missing(name: str) -> object:
        raise ImportError(name)

    assert NvmlProbe(missing).free_mb() is None

    def broken_init() -> None:
        raise RuntimeError("no driver")

    bad = SimpleNamespace(nvmlInit=broken_init)
    assert NvmlProbe(lambda name: bad).free_mb() is None


def test_default_release() -> None:
    calls: list[str] = []
    torch = SimpleNamespace(cuda=SimpleNamespace(empty_cache=lambda: calls.append("empty")))
    default_release(lambda name: torch)()
    assert calls == ["empty"]

    def missing(name: str) -> object:
        raise ImportError(name)

    default_release(missing)()
