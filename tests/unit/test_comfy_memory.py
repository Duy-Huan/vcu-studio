import signal
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from vcu_studio.engines import comfy_memory as cm
from vcu_studio.engines.talk_video import ComfyVideoClient


def fake_proc(root: Path, rss_kb: int, avail_kb: int, pid: int = 7) -> Path:
    proc = root / "proc"
    (proc / "meminfo").parent.mkdir(parents=True)
    (proc / "meminfo").write_text(f"MemTotal: 1 kB\nMemAvailable: {avail_kb} kB\n")
    (proc / "self").mkdir()
    (proc / "99").mkdir()  # a process without a command line
    (proc / "98").mkdir()
    (proc / "98" / "cmdline").write_bytes(b"python\0other.py\0")
    work = root / "comfy"
    work.mkdir()
    (proc / str(pid)).mkdir()
    (proc / str(pid) / "cmdline").write_bytes(b"python\0main.py\0--port\0" + b"8188\0")
    (proc / str(pid) / "cwd").symlink_to(work)
    (proc / str(pid) / "status").write_text(f"Name: python\nVmRSS: {rss_kb} kB\n")
    return proc


def guard(proc: Path, calls: list[Any], alive: bool = True, dies: bool = True, **kw: Any) -> cm.MemoryGuard:
    def kill(pid: int, sig: int) -> None:
        calls.append(("kill", pid, sig))
        if sig == signal.SIGTERM and dies:
            (proc / str(pid) / "status").unlink()
            (proc / str(pid) / "cmdline").unlink()
            (proc / str(pid)).rename(proc / "gone")

    return cm.MemoryGuard(
        "http://127.0.0.1:8188/",
        8188,
        proc=proc,
        kill=kill,
        spawn=lambda argv, cwd: calls.append(("spawn", argv, cwd.name)),
        alive=lambda url: alive,
        sleep=lambda _s: None,
        say=lambda line: calls.append(("say", line)),
        **kw,
    )


def test_small_server_is_left_alone(tmp_path: Path) -> None:
    calls: list[Any] = []
    g = guard(fake_proc(tmp_path, 2_000_000, 20_000_000), calls)
    assert g.relieve() is False and calls == []


def test_no_server_found(tmp_path: Path) -> None:
    proc = fake_proc(tmp_path, 1, 1)
    (proc / "7" / "cmdline").write_bytes(b"python\0main.py\0--port\0" + b"9999\0")
    assert guard(proc, []).relieve() is False


def test_bloated_server_is_restarted(tmp_path: Path) -> None:
    calls: list[Any] = []
    g = guard(fake_proc(tmp_path, 18_000_000, 20_000_000), calls)
    assert g.relieve() is True
    kinds = [c[0] for c in calls]
    assert kinds == ["say", "kill", "spawn"]
    assert calls[2][1] == ["python", "main.py", "--port", "8188"] and calls[2][2] == "comfy"


def test_squeezed_machine_restarts_a_big_server_only(tmp_path: Path) -> None:
    calls: list[Any] = []
    assert guard(fake_proc(tmp_path, 6_000_000, 1_000_000), calls).relieve() is True
    other: list[Any] = []
    small = tmp_path / "b"
    small.mkdir()
    assert guard(fake_proc(small, 500_000, 1_000_000), other).relieve() is False


def test_stubborn_server_is_killed_hard(tmp_path: Path) -> None:
    calls: list[Any] = []
    g = guard(fake_proc(tmp_path, 18_000_000, 9_000_000), calls, dies=False)
    assert g.relieve() is True
    assert ("kill", 7, signal.SIGKILL) in calls


def test_restart_that_never_answers_fails(tmp_path: Path) -> None:
    g = guard(fake_proc(tmp_path, 18_000_000, 9_000_000), [], alive=False)
    with pytest.raises(cm.ComfyMemoryError, match="did not come back"):
        g.relieve()


def test_guard_only_for_local_servers() -> None:
    assert cm.guard_for("http://127.0.0.1:8188") is not None
    assert cm.guard_for("http://localhost:8188/x") is not None
    assert cm.guard_for("http://gpu.example.com:8188") is None
    assert cm.guard_for("http://127.0.0.1") is None


def test_default_helpers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cm, "LOG", tmp_path / "log" / "c.log")
    cm._spawn([sys.executable, "-c", "print('hi')"], tmp_path)
    for _ in range(100):
        if (tmp_path / "log" / "c.log").exists() and (tmp_path / "log" / "c.log").read_text():
            break
        subprocess.run(["sleep", "0.1"], check=True)
    assert (tmp_path / "log" / "c.log").read_text().strip() == "hi"
    cm._say("note")

    class Ok:
        def __enter__(self) -> "Ok":
            return self

        def __exit__(self, *a: object) -> None:
            return None

    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: Ok())
    assert cm._alive("http://x") is True

    def boom(*a: object, **k: object) -> None:
        raise OSError("down")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    assert cm._alive("http://x") is False


def test_kb_missing_key(tmp_path: Path) -> None:
    f = tmp_path / "s"
    f.write_text("Name: x\n")
    assert cm._kb(f, "VmRSS:") == 0


def test_client_calls_the_hook_before_each_graph() -> None:
    seen: list[str] = []

    class Http:
        def post_json(self, url: str, payload: dict) -> dict:  # type: ignore[type-arg]
            seen.append("post")
            return {}

    client = ComfyVideoClient("http://x", Http(), before_run=lambda: seen.append("guard"))  # type: ignore[arg-type]
    with pytest.raises(Exception, match="no prompt_id"):
        client.run({})
    assert seen == ["guard", "post"]
