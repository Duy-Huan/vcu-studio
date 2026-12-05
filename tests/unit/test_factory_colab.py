import json
from pathlib import Path
from typing import Any

import pytest

from vcu_studio.core.runner import CommandError
from vcu_studio.factory import colab

NOW = 100_000.0


class Cli:
    """Plays vcu-colab: `new` follows a script of outcomes, `sessions` lists what is open."""

    def __init__(self, outcomes: list[str] | None = None) -> None:
        self.outcomes = list(outcomes or ["ok"])
        self.calls: list[list[str]] = []
        self.sessions = ""
        self.probe = "NVIDIA A100-SXM4-40GB, 40960 MiB\n"
        self.fail_probe = False

    def run(self, cmd: list[str]) -> str:
        self.calls.append(cmd)
        verb = cmd[5] if cmd[0] == "timeout" else cmd[1]
        if verb == "new":
            outcome = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
            if outcome != "ok":
                raise CommandError(outcome)
            self.sessions = "[vcu-a100] gpu-a100 | Hardware: A100 | Shape: Standard\n"
            return ""
        if verb == "sessions":
            return self.sessions
        if verb == "exec":
            if self.fail_probe:
                raise CommandError("kernel busy")
            return self.probe
        if verb == "stop":
            self.sessions = ""
        return ""


def _connector(root: Path, cli: Cli, **kw: Any) -> colab.ColabConnector:
    naps: list[float] = []
    box = colab.ColabConnector(
        cli, root, lambda: "vcu-a100", now=lambda: NOW, sleep=naps.append, spawn=lambda work: work(), **kw
    )  # type: ignore[arg-type]
    box.naps = naps  # type: ignore[attr-defined]
    return box


def test_connect_waits_through_503_then_shows_the_gpu(root: Path) -> None:
    cli = Cli(["HTTP 503 Service Unavailable", "HTTP 503 Service Unavailable", "ok"])
    box = _connector(root, cli, retry_sec=5)
    box.start("a100")
    state = box.status()
    assert (
        state["state"] == "ready" and state["hardware"] == "NVIDIA A100-SXM4-40GB, 40960 MiB" and state["attempt"] == 3
    )
    assert box.naps == [5, 5]  # type: ignore[attr-defined]
    assert ["vcu-colab", "new", "-s", "vcu-a100", "--gpu", "A100"] in [
        c[4:] if c[0] == "timeout" else c for c in cli.calls
    ]


def test_connect_fails_clearly(root: Path) -> None:
    box = _connector(root, Cli(["x: rejected accelerator 'H100'. You may not have quota"]))
    box.start("H100")
    assert box.status()["state"] == "failed" and "chưa có quyền" in box.status()["message"]
    limit = _connector(root, Cli(["Allocation refused (precondition failed)"]))
    limit.start("A100")
    assert limit.status()["state"] == "failed" and "giới hạn" in limit.status()["message"]
    tired = _connector(root, Cli(["boom"]), max_attempts=2, retry_sec=1)
    tired.start("A100")
    assert tired.status()["state"] == "failed" and "sau 2 lần" in tired.status()["message"]
    with pytest.raises(colab.ColabError, match="gpu must be"):
        box.start("RTX")


def test_a_refusal_because_the_session_exists_counts_as_connected(root: Path) -> None:
    cli = Cli(["Allocation refused"])
    box = _connector(root, cli)
    box.state.update(state="idle")
    cli.sessions = ""
    box.start("A100")
    assert box.status()["state"] == "failed"
    cli.sessions = "[vcu-a100] gpu | Hardware: A100\n"
    box2 = _connector(root, Cli(["Allocation refused"]))
    box2.runner.sessions = "[vcu-a100] gpu | Hardware: A100\n"  # type: ignore[attr-defined]
    box2.run("A100")  # the listing shows the session: that is a success
    assert box2.status()["state"] == "ready"


def test_an_open_session_is_reported_without_asking_again_and_can_be_cancelled_or_closed(root: Path) -> None:
    cli = Cli()
    cli.sessions = "[vcu-a100] gpu | Hardware: A100\n"
    box = _connector(root, cli)
    assert box.start("A100")["state"] == "ready" and not any("new" in c for c in cli.calls)
    box.set(state="requesting", started=NOW - 75)
    with pytest.raises(colab.ColabError, match="already"):
        box.start("A100")
    assert box.status()["elapsed"] == 75
    box.cancel()
    box.state["state"] = "idle"
    queue = _connector(root, Cli(["HTTP 503", "ok"]))
    queue.cancelled = True
    queue.run("A100")
    assert queue.status()["message"] == "Đã hủy yêu cầu."
    assert box.disconnect() is True and box.status()["state"] == "idle"
    cli.sessions = "x"
    failing = _connector(root, Cli())
    failing.runner.run = lambda cmd: (_ for _ in ()).throw(CommandError("gone"))  # type: ignore[method-assign]
    assert failing.disconnect() is False and failing.hardware(failing.listed()) is None


def test_the_probe_falls_back_to_the_listing(root: Path) -> None:
    cli = Cli()
    cli.fail_probe = True
    box = _connector(root, cli)
    box.start("A100")
    assert box.status()["hardware"] == "A100"


def test_usage_parsing_and_the_ledger(root: Path) -> None:
    assert colab.parse_usage("Current balance: 364.2 compute units\nUsage rate: 9.59/hr\nActive assignments: 1\n") == {
        "balance": 364.2,
        "rate": 9.59,
        "sessions": 1.0,
    }
    assert colab.parse_usage("nothing") == {}
    assert colab.samples(root) == []
    empty = colab.analyse(root, 300.0, 0.0, NOW, 40.0)
    assert (
        empty["hours_left"] is None
        and empty["units_per_episode"] == 7.0
        and empty["episodes_left"] == 37
        and empty["spent_24h"] == 0
    )
    colab.record(root, 400.0, 9.6, 10, NOW - 7200)
    colab.record(root, 376.0, 9.6, 13, NOW - 10)
    got = colab.analyse(root, 376.0, 9.6, NOW, 40.0)
    assert got["spent_24h"] == 24.0 and got["units_per_episode"] == 8.0  # 24 units for 3 episodes
    assert (
        got["reach_episode"] == 13 + 42 and got["reach_season"] == 6
    )  # 13 committed + 42 more episodes: season 6 (episodes 55-66)
    assert got["hours_left"] == 35.0 and got["episodes_left"] == 42 and len(got["history"]) == 2
    assert [r["balance"] for r in colab.samples(root, NOW - 100)] == [376.0]
    (root / "data" / "colab_usage.jsonl").write_text(
        json.dumps({"time": NOW, "balance": 1, "rate": 0, "committed": 0}) + "\n"
    )
    assert colab.analyse(root, 1.0, 0.0, NOW, 0.0)["units_per_episode"] == 7.0


REAL_503 = (
    "timeout failed: ColabRequestError: Failed to issue request POST "
    "https://colab.research.google.com/tun/m/assign?nbh=e2775644_1777_473d_b1d0_4b9b626cd2b7........&variant=GPU&accelerator=L4: "
    "Service Unavailable"
)  # the text `colab new` really returned for L4 on 2026-12-04 (kept as it came from Google)


def test_the_real_google_503_text_is_recognised_as_no_free_gpu_and_retried(root: Path) -> None:
    cli = Cli([REAL_503, REAL_503, "ok"])
    box = _connector(root, cli, retry_sec=5)
    messages: list[str] = []
    original = box.set
    box.set = lambda **kw: (messages.append(kw.get("message", "")), original(**kw))[1]  # type: ignore[method-assign]
    box.start("L4")
    assert box.status()["state"] == "ready" and box.status()["attempt"] == 3
    waiting = [m for m in messages if "Google chưa có L4 rảnh (503)" in m]
    assert len(waiting) == 2 and "thử lại sau 5 giây (lần 1/40)" in waiting[0]
