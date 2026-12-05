"""Alerts: what a person must know, kept in data/factory_alerts.jsonl (the dashboard and the AI read it) and, when a webhook is
configured, posted there too (Slack, Discord, Telegram bridges and the like all take a small JSON body). Repeats are muted."""

from __future__ import annotations

import json
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

ALERTS_FILE = "factory_alerts.jsonl"


def post_json(url: str, body: dict[str, Any]) -> None:
    request = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    urllib.request.urlopen(request, timeout=10).read()


class Alerts:
    def __init__(
        self,
        root: Path,
        webhook: str = "",
        now: Callable[[], float] = time.time,
        post: Callable[[str, dict[str, Any]], None] = post_json,
        mute_sec: float = 3600.0,
    ) -> None:
        self.root, self.webhook, self.now, self.post, self.mute_sec = root, webhook, now, post, mute_sec
        self.last: dict[str, float] = {}

    def send(self, kind: str, text: str, key: str = "") -> bool:
        """Record an alert (and post it). False when the same kind and key was already sent within `mute_sec`."""
        slot = f"{kind}:{key}"
        if self.now() - self.last.get(slot, -1e12) < self.mute_sec:
            return False
        self.last[slot] = self.now()
        line = json.dumps({"time": self.now(), "kind": kind, "text": text}, ensure_ascii=False)
        file = self.root / "data" / ALERTS_FILE
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open("a", encoding="utf-8") as out:
            out.write(line + "\n")
        if self.webhook:
            try:
                self.post(self.webhook, {"text": f"[vcu factory] {text}", "kind": kind})
            except Exception:  # noqa: BLE001 - an unreachable webhook never stops the factory
                pass
        return True


def recent(root: Path, limit: int = 20) -> list[dict[str, Any]]:
    file = root / "data" / ALERTS_FILE
    rows = [json.loads(x) for x in file.read_text(encoding="utf-8").splitlines() if x.strip()] if file.exists() else []
    return rows[-limit:]
