import json
from pathlib import Path

import pytest

from vcu_studio.core.runner import CommandError
from vcu_studio.factory import colab
from vcu_studio.factory.service import FactoryService, ServiceError

USAGE = "Current balance: {b} compute units\nUsage rate: 9.59/hr\nActive assignments: 1\n"


class Cli:
    def __init__(self) -> None:
        self.balance = 300.0
        self.sessions = ""
        self.calls: list[list[str]] = []
        self.usage_fails = False

    def run(self, cmd: list[str]) -> str:
        self.calls.append(cmd)
        verb = cmd[5] if cmd[0] == "timeout" else cmd[1]
        if verb == "usage":
            if self.usage_fails:
                raise CommandError("no login")
            return USAGE.format(b=self.balance)
        if verb == "sessions":
            return self.sessions
        if verb == "new":
            self.sessions = "[vcu-a100] gpu | Hardware: A100\n"
        if verb == "exec":
            return "NVIDIA A100, 40960 MiB\n"
        return ""


class Stories:
    def episodes(self) -> list[int]:
        return [1]


@pytest.fixture
def parts(root: Path) -> tuple[FactoryService, Cli, list[float]]:
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "universe_state.json").write_text(json.dumps({"episode_count": 12}))
    cli, clock = Cli(), [1000.0]
    connector = colab.ColabConnector(
        cli, root, lambda: "vcu-a100", now=lambda: clock[0], sleep=lambda s: None, spawn=lambda work: work()
    )  # type: ignore[arg-type]
    return FactoryService(root, Stories(), cli, now=lambda: clock[0], connector=connector), cli, clock  # type: ignore[arg-type]


def test_usage_is_read_cached_and_recorded(parts: tuple[FactoryService, Cli, list[float]], root: Path) -> None:
    svc, cli, clock = parts
    first = svc.colab_usage()
    assert (
        first["available"] is True
        and first["balance"] == 300.0
        and first["rate"] == 9.59
        and first["episodes_left"] == 37
    )
    cli.balance = 290.0
    assert svc.colab_usage()["balance"] == 300.0  # cached for 30 s
    clock[0] += 40
    assert svc.colab_usage()["balance"] == 290.0 and len(colab.samples(root)) == 2
    cli.usage_fails = True
    assert svc.colab_usage(0) == {"available": False, "balance": None, "rate": None, "history": []}


def test_connect_status_and_stop(parts: tuple[FactoryService, Cli, list[float]]) -> None:
    svc, cli, _ = parts
    idle = svc.colab_status()
    assert (
        idle["state"] == "idle" and idle["up"] is False and idle["session"] == "vcu-a100" and idle["usage"]["available"]
    )
    state = svc.colab_connect("web", "l4")
    assert state["state"] == "ready" and svc.cfg.colab_gpu == "L4"  # the choice is remembered for the renders
    assert svc.colab_status()["up"] is True
    assert [r["action"] for r in svc.audit_log(5)][-2:] == ["set", "colab_connect"]
    svc.colab_cancel("web")
    assert svc.connector.cancelled is True
    assert svc.colab_stop("web") is True
    cli.sessions = "[vcu-a100] gpu | Hardware: A100\n"
    assert svc.colab_status()["state"] == "ready"  # opened by somebody else: still reported as connected


def test_connect_is_refused_under_the_minimum_balance_and_for_bad_requests(
    parts: tuple[FactoryService, Cli, list[float]],
) -> None:
    svc, cli, _ = parts
    cli.balance = 20.0
    with pytest.raises(ServiceError, match="under the minimum 40"):
        svc.colab_connect("ai")
    cli.balance = 300.0
    with pytest.raises(ServiceError, match="gpu must be"):
        svc.colab_connect("ai", "RTX")
    cli.usage_fails = True  # units unreadable: not a reason to refuse
    assert svc.colab_connect("ai", "A100")["state"] == "ready"


def test_a_service_builds_its_own_connector(root: Path) -> None:
    svc = FactoryService(root, Stories(), Cli())  # type: ignore[arg-type]
    assert svc.connector.session() == "vcu-a100"
