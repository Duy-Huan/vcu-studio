"""FastMCP server: 5 resources, 1 prompt, 9 tools. Transports: stdio (local) and SSE (sandbox bridge)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

from vcu_studio.service import StudioService

EXPECTED = (9, 5, 1)  # tools, resources, prompts


def _j(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False)


def create_server(service: StudioService, host: str = "127.0.0.1", port: int = 8766) -> FastMCP:
    mcp = FastMCP(
        "vcu-studio",
        host=host,
        port=port,
        instructions="VCU Studio - kênh Anh em Vườn Cừa. Mọi video phải dài hơn 1 phút (61-90s).",
    )

    @mcp.resource("vcu://bible/characters")
    def characters() -> str:
        return service.characters_json()

    @mcp.resource("vcu://bible/locations")
    def locations() -> str:
        return service.locations_json()

    @mcp.resource("vcu://bible/phases")
    def phases() -> str:
        return service.phases_json()

    @mcp.resource("vcu://state/lore")
    def lore() -> str:
        return service.lore_json()

    @mcp.resource("vcu://config/current")
    def config() -> str:
        return service.config_json()

    @mcp.prompt()
    def vcu_write_satire_episode(topic: str, characters: str = "") -> str:
        """Showrunner prompt with the DirectorBrief and the > 1 minute rule embedded."""
        return service.satire_prompt(topic, characters)

    @mcp.tool()
    def fetch_vn_trending_news(limit: int = 8) -> str:
        """Fetch hot Vietnamese news ranked by village-satire themes (sensitive topics filtered)."""
        return _j(service.news(limit))

    @mcp.tool()
    def prepare_script_brief(
        topic: str | None = None, characters: str | None = None, scene_id: str | None = None, use_news: bool = False
    ) -> str:
        """Build the DirectorBrief (cast, scene, Easter Eggs, setup to pay off, 61-90s word range)."""
        return _j(service.brief(topic, characters, scene_id, use_news))

    @mcp.tool()
    def save_and_validate_script(script_json: str) -> str:
        """Validate an EpisodeScript (must be 61-90s) and save output/ep_XXX/script.json."""
        return _j(service.save_script(script_json))

    @mcp.tool()
    def produce_episode_video(script_path: str, dry_run: bool = False) -> str:
        """Render the episode locally (TTS -> lip-sync -> subtitles -> FFmpeg). Final file is gated to > 60s."""
        return _j(service.produce(script_path, dry_run))

    @mcp.tool()
    def commit_episode_lore(script_path: str, video_path: str) -> str:
        """Make the rendered episode canon in universe_state.json (refuses videos <= 60s)."""
        return _j(service.commit_lore(script_path, video_path))

    @mcp.tool()
    def upload_to_tiktok(
        video_path: str,
        caption: str,
        hashtags: str = "",
        visibility: str | None = None,
        schedule_time: str | None = None,
        allow_public: bool = False,
        dry_run: bool = False,
    ) -> str:
        """Upload to TikTok (private by default, AI label on, refuses videos <= 60s)."""
        return _j(service.upload(video_path, caption, hashtags, visibility, schedule_time, allow_public, dry_run))

    @mcp.tool()
    def get_job_status(job_id: int) -> str:
        """Status, result and logs of a render/upload job."""
        return _j(service.job_status(job_id))

    @mcp.tool()
    def update_studio_config(key: str, value: str) -> str:
        """Change config.yaml (e.g. tts_engine, lipsync_engine). duration.min_sec can never be <= 60."""
        return _j(service.update_config(key, value))

    @mcp.tool()
    def generate_reference_assets(
        only: str | None = None, ids: str | None = None, backend: str | None = None, overwrite: bool = False
    ) -> str:
        """Generate character/location reference images (placeholder or ComfyUI)."""
        return _j(service.generate_assets(only, ids, backend, overwrite))

    return mcp


def run_server(root: Path, transport: str, host: str, port: int) -> None:
    server = create_server(StudioService(root), host, port)
    server.run(transport=transport)  # type: ignore[arg-type]


async def inspect_server(server: FastMCP) -> tuple[int, int, int]:
    return len(await server.list_tools()), len(await server.list_resources()), len(await server.list_prompts())


def probe_sse(url: str, transport: httpx.BaseTransport | None = None, timeout: float = 3.0) -> str | None:
    """Return None when the SSE endpoint answers, else a human-readable problem."""
    try:
        with httpx.Client(transport=transport, timeout=timeout) as client, client.stream("GET", url) as response:
            if response.status_code != 200:
                return f"HTTP {response.status_code}"
            if "text/event-stream" not in response.headers.get("content-type", ""):
                return "not an SSE endpoint (content-type)"
            return None
    except httpx.HTTPError as exc:
        return str(exc) or type(exc).__name__
