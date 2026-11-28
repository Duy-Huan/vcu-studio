"""MCP server: registry via FastMCP API, plus real stdio + SSE sessions in subprocesses."""

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from vcu_studio import mcp_server
from vcu_studio.core.lore_manager import LoreManager
from vcu_studio.service import StudioService

TOOLS = {
    "fetch_vn_trending_news",
    "prepare_script_brief",
    "save_and_validate_script",
    "produce_episode_video",
    "commit_episode_lore",
    "upload_to_tiktok",
    "get_job_status",
    "update_studio_config",
    "generate_reference_assets",
    "lock_character_master",
    "unlock_character_master",
    "analyze_news_for_satire",
    "plan_episode_story",
    "get_dialogue_guide",
    "review_script_craft",
    "plan_shot_actions",
}
RESOURCES = {
    "vcu://bible/characters",
    "vcu://bible/locations",
    "vcu://bible/phases",
    "vcu://state/lore",
    "vcu://config/current",
}


def text_of(result: Any) -> str:
    content = result[0] if isinstance(result, tuple) else result
    return str(content[0].text)


@pytest.mark.asyncio
async def test_registry_has_all_tools_resources_prompt(root: Path, lore: LoreManager) -> None:
    server = mcp_server.create_server(StudioService(root))
    assert {t.name for t in await server.list_tools()} == TOOLS
    assert {str(r.uri) for r in await server.list_resources()} == RESOURCES
    assert [p.name for p in await server.list_prompts()] == ["vcu_write_satire_episode"]


@pytest.mark.asyncio
async def test_tools_return_json(root: Path, lore: LoreManager) -> None:
    server = mcp_server.create_server(StudioService(root))
    cfg = json.loads(text_of(await server.call_tool("update_studio_config", {"key": "mcp_port", "value": "9000"})))
    assert cfg["ok"] and cfg["config"]["mcp_port"] == 9000
    brief = json.loads(text_of(await server.call_tool("prepare_script_brief", {"topic": "giá vàng"})))
    assert brief["ok"] and brief["brief"]["word_range"] == [186, 252]
    res = await server.read_resource("vcu://bible/characters")
    assert len(json.loads(list(res)[0].content)) == 10
    for uri in RESOURCES - {"vcu://bible/characters"}:
        assert json.loads(list(await server.read_resource(uri))[0].content), uri
    prompt = await server.get_prompt("vcu_write_satire_episode", {"topic": "giá vàng", "characters": "cau_vang"})
    assert "giá vàng" in prompt.messages[0].content.text  # type: ignore[union-attr]


@pytest.mark.asyncio
async def test_each_tool_wrapper_delegates(root: Path, lore: LoreManager, sample_script: dict[str, Any]) -> None:
    server = mcp_server.create_server(StudioService(root))
    calls = {
        "fetch_vn_trending_news": {"limit": 1},
        "save_and_validate_script": {"script_json": json.dumps(sample_script)},
        "produce_episode_video": {"script_path": str(root / "nope.json"), "dry_run": True},
        "commit_episode_lore": {"script_path": str(root / "nope.json"), "video_path": str(root / "nope.mp4")},
        "upload_to_tiktok": {"video_path": str(root / "nope.mp4"), "caption": "x", "dry_run": True},
        "get_job_status": {"job_id": 42},
        "generate_reference_assets": {"only": "scenes", "ids": "tap_hoa_ba_tam", "backend": "placeholder"},
        "lock_character_master": {"character_id": "cau_vang"},
        "unlock_character_master": {"character_id": "cau_vang"},
        "analyze_news_for_satire": {"title": "Giá vàng tăng", "url": "https://vnexpress.net/a"},
        "plan_episode_story": {"title": "Giá vàng tăng", "url": "https://vnexpress.net/a"},
        "get_dialogue_guide": {"characters": "cau_vang"},
        "review_script_craft": {"script_json": json.dumps(sample_script)},
        "plan_shot_actions": {"script_json": json.dumps(sample_script)},
    }
    for name, args in calls.items():
        assert "ok" in json.loads(text_of(await server.call_tool(name, args))), name


def test_run_server_uses_transport(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Any] = []
    monkeypatch.setattr(mcp_server.FastMCP, "run", lambda self, transport: seen.append((transport, self.settings.port)))
    mcp_server.run_server(root, "sse", "127.0.0.1", 9911)
    mcp_server.run_server(root, "stdio", "127.0.0.1", 9911)
    assert [t for t, _ in seen] == ["sse", "stdio"] and seen[0][1] == 9911


# ------------------------------------------------------------- real transports
def _env(root: Path) -> dict[str, str]:
    return {**os.environ, "VCU_HOME": str(root)}


@pytest.mark.asyncio
async def test_real_stdio_session(root: Path, lore: LoreManager) -> None:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=sys.executable, args=["-m", "vcu_studio.cli", "mcp"], env=_env(root))
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        assert {t.name for t in (await session.list_tools()).tools} == TOOLS


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.mark.asyncio
async def test_real_sse_session(root: Path, lore: LoreManager) -> None:
    from mcp import ClientSession
    from mcp.client.sse import sse_client

    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "vcu_studio.cli", "mcp", "--transport", "sse", "--port", str(port)],
        env=_env(root),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(100):
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    break
            await asyncio.sleep(0.1)
            time.sleep(0)
        async with sse_client(f"http://127.0.0.1:{port}/sse") as (r, w), ClientSession(r, w) as session:
            await session.initialize()
            assert {t.name for t in (await session.list_tools()).tools} == TOOLS
    finally:
        proc.terminate()
        proc.wait(timeout=10)
