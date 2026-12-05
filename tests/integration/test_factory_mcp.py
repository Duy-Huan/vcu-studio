"""The factory MCP endpoint: Bearer token, tools an AI may use (and none it may not), end to end over streamable HTTP."""

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from vcu_studio.factory import auth
from vcu_studio.factory import episodes as ep
from vcu_studio.factory.service import FactoryService
from vcu_studio.web.app import create_app

URL = "http://127.0.0.1:8765/mcp"
FORBIDDEN = ("upload", "tiktok", "lock", "unlock", "delete", "remove", "commit", "generate")


class Probe:
    def free_mb(self) -> int | None:
        return 1


class Stories:
    def episodes(self) -> list[int]:
        return list(range(1, 31))

    def paths(self) -> dict[int, str]:
        return {13: "stories/ep_013.json"}

    def load(self, episode: int) -> dict[str, Any]:
        return {"title": "Tập mười ba", "hook": [{"character_id": "be_na", "text": "Chào", "action": "vẫy tay"}]}


class Colab:
    def run(self, cmd: list[str]) -> str:
        return ""


@pytest.fixture
def app(root: Path) -> Any:
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "universe_state.json").write_text(json.dumps({"episode_count": 12}))
    factory = FactoryService(root, Stories(), Colab(), now=lambda: 10.0)  # type: ignore[arg-type]
    return create_app(root, probe=Probe(), factory=factory)  # type: ignore[arg-type]


def _call(app: Any, token: str, work: Any) -> Any:
    def factory(headers: Any = None, timeout: Any = None, auth: Any = None) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), headers=headers, timeout=timeout, auth=auth)

    async def go() -> Any:
        async with app.router.lifespan_context(app):
            async with streamablehttp_client(
                URL, headers={"Authorization": f"Bearer {token}"}, httpx_client_factory=factory
            ) as (r, w, _):
                async with ClientSession(r, w) as session:
                    await session.initialize()
                    return await work(session)

    return asyncio.run(go())


def _text(result: Any) -> dict[str, Any]:
    return json.loads(result.content[0].text)  # type: ignore[no-any-return]


def test_the_endpoint_needs_the_token(app: Any, root: Path) -> None:
    with TestClient(
        app, base_url="http://127.0.0.1:8765"
    ) as web:  # the context manager runs the lifespan the MCP app needs
        check_token(web, root)


def check_token(web: TestClient, root: Path) -> None:
    assert web.post("/mcp", json={}).status_code == 401
    assert web.post("/mcp", json={}, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert web.post("/mcp", json={}, headers={"Authorization": "Basic abc"}).status_code == 401
    token = auth.ensure_token(root)
    assert oct((root / "data" / "mcp_token").stat().st_mode & 0o777) == "0o600"
    assert web.post("/mcp", json={}, headers={"Authorization": f"Bearer {token}"}).status_code != 401
    assert web.get("/no-such-page").status_code == 404  # only /mcp is gated
    rotated = auth.ensure_token(root, rotate=True)
    assert rotated != token and not auth.valid(root, f"Bearer {token}") and auth.valid(root, f"Bearer {rotated}")
    assert not auth.valid(root / "elsewhere", f"Bearer {rotated}")


def test_connection_snippets_and_token_endpoints(app: Any, root: Path) -> None:
    web = TestClient(app, base_url="http://127.0.0.1:8765")
    info = web.get("/api/factory/connect").json()
    assert info["url"] == URL and "<TOKEN>" in info["snippets"]["claude"]
    shown = web.post("/api/factory/connect/token").json()
    assert shown["token"] == auth.ensure_token(root) and f"Bearer {shown['token']}" in shown["snippets"]["claude"]
    assert '"serverUrl"' in shown["snippets"]["antigravity"] and "bearer_token_env_var" in shown["snippets"]["codex"]
    new = web.post("/api/factory/connect/token", data={"rotate": "true"}).json()["token"]
    assert new != shown["token"] and web.get("/api/factory/audit").json()[-1]["action"] == "rotate_token"


def test_an_ai_can_run_the_factory_but_not_upload_or_lock(app: Any, root: Path) -> None:
    token = auth.ensure_token(root)

    async def work(session: ClientSession) -> dict[str, Any]:
        tools = [t.name for t in (await session.list_tools()).tools]
        out: dict[str, Any] = {"tools": tools}
        out["status"] = _text(await session.call_tool("factory_status", {}))
        out["produce"] = _text(await session.call_tool("factory_produce", {"episodes": [13, 14]}))
        out["too_many"] = _text(await session.call_tool("factory_produce", {"season": 9, "until": 99}))
        out["story"] = _text(await session.call_tool("factory_story", {"episode": 13}))
        out["no_board"] = _text(await session.call_tool("factory_storyboard", {"episode": 13}))
        out["no_frames"] = _text(await session.call_tool("factory_frames", {"episode": 13}))
        folder = ep.episode_dir(root, 13)
        (folder / "storyboard").mkdir(parents=True)
        (folder / "storyboard" / "storyboard.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        (folder / "qc").mkdir()
        (folder / "qc" / "seg_000_ab_f1.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        out["board"] = await session.call_tool("factory_storyboard", {"episode": 13})
        out["frames"] = await session.call_tool("factory_frames", {"episode": 13})
        for name, args in (
            ("pause", {}),
            ("resume", {}),
            ("approve", {"episode": 13}),
            ("hold", {"episode": 13, "reason": "odd"}),
            ("release", {"episode": 13}),
            ("cancel", {"episode": 14}),
            ("colab_stop", {}),
            ("set", {"key": "colab_min_balance", "value": "60"}),
            ("retake", {"episode": 13, "line": 0, "staging": "only the cat"}),
            ("set_action", {"episode": 13, "line": 0, "action": "waves"}),
            ("episode", {"episode": 13}),
            ("qc", {"episode": 13}),
            ("events", {}),
            ("audit", {}),
            ("preflight", {}),
            ("storyboard_map", {"episode": 13}),
            ("alerts", {}),
            ("colab_status", {}),
            ("colab_usage", {}),
            ("colab_connect", {"gpu": "T4"}),
        ):
            out[name] = _text(await session.call_tool(f"factory_{name}", args))
        out["bad_set"] = _text(await session.call_tool("factory_set", {"key": "drive_dir", "value": "/"}))
        out["resources"] = [str(r.uri) for r in (await session.list_resources()).resources]
        out["status_resource"] = json.loads((await session.read_resource("vcu://factory/status")).contents[0].text)  # type: ignore[union-attr]
        out["queue_resource"] = json.loads((await session.read_resource("vcu://factory/queue")).contents[0].text)  # type: ignore[union-attr]
        out["prompt"] = (
            (await session.get_prompt("vcu_run_factory", {"goal": "make season 2"})).messages[0].content.text
        )  # type: ignore[union-attr]
        return out

    got = _call(app, token, work)
    assert len(got["tools"]) == 25 and not [t for t in got["tools"] if any(word in t for word in FORBIDDEN)]
    assert got["status"]["committed"] == 12 and got["status"]["settings"]["colab_gpu"] == "A100"
    assert got["produce"]["order"]["episodes"] == [13, 14] and got["produce"]["order"]["by"].startswith("mcp")
    assert got["too_many"]["ok"] is False
    assert got["story"]["title"] == "Tập mười ba"
    assert got["no_board"]["ok"] is False and got["no_frames"]["ok"] is False
    assert [c.type for c in got["board"].content] == ["text", "image"]
    assert [c.type for c in got["frames"].content] == ["text", "image"]
    assert got["retake"]["ok"] is False and "no script" in got["retake"]["error"]
    assert got["set_action"]["ok"] is False and "no script" in got["set_action"]["error"]
    assert got["set"]["set"] == {"colab_min_balance": 60.0} and got["bad_set"]["ok"] is False
    assert (
        got["release"]["released"] is True and got["colab_stop"]["stopped"] is True and got["pause"]["paused"] is True
    )
    assert got["episode"]["stage"] == "held" or got["episode"]["stage"] in ("boarded", "scripted", "queued")
    assert got["audit"]["audit"][-1]["action"] == "set" and set(got["resources"]) == {
        "vcu://factory/status",
        "vcu://factory/queue",
    }
    assert got["storyboard_map"] == {"ok": True, "pictures": []}
    assert got["preflight"]["ok"] is True and got["alerts"]["ok"] is True
    assert got["colab_usage"]["available"] is False and got["colab_status"]["state"] == "idle"
    assert got["colab_connect"]["ok"] is True and got["colab_connect"]["colab"]["state"] == "requesting"
    assert got["status_resource"]["committed"] == 12 and got["queue_resource"][0]["number"] == 13
    assert "make season 2" in got["prompt"]


def test_an_unknown_client_name_is_recorded_as_plain_mcp(app: Any, root: Path) -> None:
    token = auth.ensure_token(root)

    async def work(session: ClientSession) -> Any:
        return _text(await session.call_tool("factory_pause", {}))

    assert _call(app, token, work)["paused"] is True
    assert FactoryService(root, Stories(), Colab()).audit_log(1)[0]["by"].startswith("mcp")  # type: ignore[arg-type]
