import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from vcu_studio.factory import alerts


def test_an_alert_is_recorded_posted_and_muted_when_repeated(root: Path) -> None:
    sent: list[tuple[str, dict[str, Any]]] = []
    clock = {"t": 100.0}
    box = alerts.Alerts(
        root, "http://hook", now=lambda: clock["t"], post=lambda url, body: sent.append((url, body)), mute_sec=60
    )
    assert box.send("hold", "episode 12 is held", "12") is True
    assert box.send("hold", "episode 12 is held", "12") is False  # the same thing again within a minute
    assert box.send("hold", "episode 13 is held", "13") is True  # another episode is another alert
    clock["t"] += 61
    assert box.send("hold", "episode 12 is held", "12") is True
    assert [row["text"] for row in alerts.recent(root)] == [
        "episode 12 is held",
        "episode 13 is held",
        "episode 12 is held",
    ]
    assert sent[0] == ("http://hook", {"text": "[vcu factory] episode 12 is held", "kind": "hold"}) and len(sent) == 3
    assert [row["text"] for row in alerts.recent(root, 1)] == ["episode 12 is held"]
    assert alerts.recent(root / "elsewhere") == []


def test_an_unreachable_webhook_never_breaks_the_factory(root: Path) -> None:
    def broken(url: str, body: dict[str, Any]) -> None:
        raise OSError("unreachable")

    box = alerts.Alerts(root, "http://hook", post=broken)
    assert box.send("units", "low") is True and alerts.recent(root)[0]["kind"] == "units"
    quiet = alerts.Alerts(root, "")  # no webhook: nothing is posted
    assert quiet.send("units", "low again") is True


def test_post_json_really_posts_a_json_body() -> None:
    got: list[Any] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.handle_request)
    thread.start()
    alerts.post_json(f"http://127.0.0.1:{server.server_port}/hook", {"text": "hi"})
    thread.join(5)
    server.server_close()
    assert got == [{"text": "hi"}]


@pytest.mark.parametrize("limit", [1, 5])
def test_recent_returns_the_newest(root: Path, limit: int) -> None:
    box = alerts.Alerts(root, mute_sec=0)
    for i in range(7):
        box.send("k", f"alert {i}", str(i))
    assert [r["text"] for r in alerts.recent(root, limit)][-1] == "alert 6" and len(alerts.recent(root, limit)) == limit
