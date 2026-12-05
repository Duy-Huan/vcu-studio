"""Connect to a Colab GPU from the dashboard, like the Colab web page: press Connect, watch it request, allocate and verify the
GPU, and see at once whether a session was obtained. Also the compute-unit ledger the dashboard and the AI read.

`colab new` for a strong GPU often answers 503 (Google has no free GPU, googlecolab/google-colab-cli #273/#282/#292), so the
connector keeps asking, says what it is waiting for, and gives up only after `max_attempts`. The session gets the name the
factory renders on (`factory.colab_session`), so a session opened here is used by the next render."""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from vcu_studio.core.runner import CommandError, Runner
from vcu_studio.engines.colab_client import BINARY, WALL_SEC
from vcu_studio.factory.episodes import season_of
from vcu_studio.factory.settings import GPUS

USAGE_FILE = "colab_usage.jsonl"
PROBE = 'import subprocess\nprint(subprocess.run("nvidia-smi --query-gpu=name,memory.total --format=csv,noheader", shell=True, capture_output=True, text=True).stdout.strip())\n'
DEFAULT_UNITS_PER_EPISODE = 7.0  # measured on an A100: about 6-7 units for one episode of 12-13 clips
IDLE: dict[str, Any] = {
    "state": "idle",
    "gpu": None,
    "attempt": 0,
    "message": "",
    "started": None,
    "ready_at": None,
    "hardware": None,
}


class ColabError(Exception):
    code = "COLAB_REFUSED"


def parse_usage(text: str) -> dict[str, float]:
    found: dict[str, float] = {}
    for key, pattern in (
        ("balance", r"balance:\s*([\d.]+)"),
        ("rate", r"rate:\s*([\d.]+)"),
        ("sessions", r"assignments:\s*(\d+)"),
    ):
        match = re.search(pattern, text)
        if match:
            found[key] = float(match.group(1))
    return found


class ColabConnector:
    def __init__(
        self,
        runner: Runner,
        root: Path,
        session: Callable[[], str],
        now: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        spawn: Callable[[Callable[[], None]], None] | None = None,
        max_attempts: int = 40,
        retry_sec: float = 20.0,
    ) -> None:
        self.runner, self.root, self.session, self.now, self.sleep = runner, root, session, now, sleep
        self.spawn = spawn or (lambda work: threading.Thread(target=work, daemon=True).start())
        self.max_attempts, self.retry_sec = max_attempts, retry_sec
        self.state: dict[str, Any] = dict(IDLE)
        self.cancelled = False
        self.lock = threading.Lock()

    # ------------------------------------------------------------------ state
    def set(self, **changes: Any) -> None:
        with self.lock:
            self.state.update(changes)

    def status(self) -> dict[str, Any]:
        with self.lock:
            state = dict(self.state)
        state["elapsed"] = (
            round(self.now() - state["started"]) if state["started"] and state["state"] == "requesting" else None
        )
        return state

    def listed(self) -> str:
        try:
            return self.runner.run([BINARY, "sessions"])
        except CommandError:
            return ""

    def hardware(self, listing: str) -> str | None:
        match = re.search(rf"\[{re.escape(self.session())}\].*?Hardware:\s*(\w+)", listing)
        return match.group(1) if match else None

    # ------------------------------------------------------------------ connect
    def start(self, gpu: str) -> dict[str, Any]:
        gpu = gpu.upper()
        if gpu not in GPUS:
            raise ColabError(f"gpu must be one of {', '.join(GPUS)}")
        if self.status()["state"] == "requesting":
            raise ColabError("a connection is already being requested")
        existing = self.hardware(self.listed())
        if existing:
            self.set(
                state="ready",
                gpu=existing,
                message=f"Đã có phiên {existing} đang mở.",
                hardware=existing,
                ready_at=self.now(),
            )
            return self.status()
        self.cancelled = False
        self.set(
            state="requesting",
            gpu=gpu,
            attempt=0,
            started=self.now(),
            message=f"Đang gửi yêu cầu {gpu} tới Google…",
            hardware=None,
            ready_at=None,
        )
        self.spawn(lambda: self.run(gpu))
        return self.status()

    def run(self, gpu: str) -> None:
        session = self.session()
        for attempt in range(1, self.max_attempts + 1):
            if self.cancelled:
                self.set(state="idle", message="Đã hủy yêu cầu.")
                return
            self.set(
                attempt=attempt,
                message=f"Đang xin {gpu} (lần {attempt}/{self.max_attempts})… Google có thể mất vài phút để cấp.",
            )
            try:
                self.runner.run(
                    ["timeout", "-k", "10", str(WALL_SEC["new"]), BINARY, "new", "-s", session, "--gpu", gpu]
                )
                break
            except CommandError as exc:
                text = str(exc)
                if "rejected accelerator" in text:
                    self.set(state="failed", message=f"Tài khoản chưa có quyền dùng {gpu}.")
                    return
                if "Allocation refused" in text:
                    if self.hardware(self.listed()):
                        break  # the session exists already (opened by the factory or the web)
                    self.set(
                        state="failed",
                        message="Colab từ chối: đã đạt giới hạn số phiên GPU của tài khoản. Đóng phiên khác rồi thử lại.",
                    )
                    return
                busy = "503" in text or "Unavailable" in text
                self.set(
                    message=(f"Google chưa có {gpu} rảnh (503)" if busy else "Lỗi khi xin GPU")
                    + f", thử lại sau {self.retry_sec:.0f} giây (lần {attempt}/{self.max_attempts})."
                )
                self.sleep(self.retry_sec)
        else:
            self.set(
                state="failed", message=f"Không xin được {gpu} sau {self.max_attempts} lần. Thử GPU khác hoặc lúc khác."
            )
            return
        self.set(message="Đã cấp máy, đang kiểm tra GPU…")
        probe = self.root / "data" / "colab_probe.py"
        probe.parent.mkdir(parents=True, exist_ok=True)
        probe.write_text(PROBE, encoding="utf-8")
        try:
            seen = (
                self.runner.run([BINARY, "exec", "-s", session, "-f", str(probe), "--timeout", "120"])
                .strip()
                .splitlines()
            )
        except CommandError:
            seen = []
        hardware = seen[-1] if seen else (self.hardware(self.listed()) or gpu)
        self.set(state="ready", hardware=hardware, ready_at=self.now(), message=f"Đã kết nối: {hardware}.")

    def cancel(self) -> None:
        self.cancelled = True

    def disconnect(self) -> bool:
        try:
            self.runner.run([BINARY, "stop", "-s", self.session()])
            stopped = True
        except CommandError:
            stopped = False
        self.set(**{**IDLE, "message": "Đã ngắt kết nối." if stopped else "Không đóng được phiên (có thể đã đóng)."})
        return stopped


# ---------------------------------------------------------------------- compute-unit ledger
def record(root: Path, balance: float, rate: float, committed: int, now: float) -> None:
    file = root / "data" / USAGE_FILE
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("a", encoding="utf-8") as out:
        out.write(json.dumps({"time": now, "balance": balance, "rate": rate, "committed": committed}) + "\n")


def samples(root: Path, since: float = 0.0) -> list[dict[str, float]]:
    file = root / "data" / USAGE_FILE
    rows = [json.loads(x) for x in file.read_text(encoding="utf-8").splitlines() if x.strip()] if file.exists() else []
    return [r for r in rows if r["time"] >= since]


def analyse(root: Path, balance: float, rate: float, now: float, min_balance: float) -> dict[str, Any]:
    """What the units mean: spent lately, hours and episodes left, and the measured cost of one episode."""
    day = samples(root, now - 86400)
    spent = max(0.0, day[0]["balance"] - balance) if day else 0.0
    per_episode = DEFAULT_UNITS_PER_EPISODE
    made = (day[-1]["committed"] - day[0]["committed"]) if len(day) > 1 else 0
    if made > 0 and spent > 0:
        per_episode = round(spent / made, 2)
    usable = max(0.0, balance - min_balance)
    committed = int(day[-1]["committed"]) if day else 0
    reach = committed + int(usable / per_episode) if per_episode else committed
    return {
        "balance": balance,
        "rate": rate,
        "spent_24h": round(spent, 2),
        "hours_left": round(usable / rate, 1) if rate > 0 else None,
        "units_per_episode": per_episode,
        "episodes_left": int(usable / per_episode) if per_episode else 0,
        "min_balance": min_balance,
        "reach_episode": reach,
        "reach_season": season_of(reach) if reach else None,
        "history": [{"t": r["time"], "balance": r["balance"]} for r in day[-240:]],
    }
