"""FastMCP server: 5 resources, 1 prompt, 16 tools. Transports: stdio (local) and SSE (sandbox bridge)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

from vcu_studio.service import StudioService

EXPECTED = (16, 5, 1)  # tools, resources, prompts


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
        """Fetch hot news from OFFICIAL Vietnamese outlets, ranked by village-satire themes (sensitive topics filtered)."""
        return _j(service.news(limit))

    @mcp.tool()
    def prepare_script_brief(
        topic: str | None = None, characters: str | None = None, scene_id: str | None = None, use_news: bool = False
    ) -> str:
        """Build the DirectorBrief (cast, scene, Easter Eggs, setup to pay off, 61-90s word range)."""
        return _j(service.brief(topic, characters, scene_id, use_news))

    @mcp.tool()
    def analyze_news_for_satire(title: str, url: str, summary: str = "") -> str:
        """Step 1 of the craft: turn an OFFICIAL news article (url required) into satire angles - social phenomenon,
        paradox, suggested cast and location, satire devices. Blocks forbidden topics and unofficial sources."""
        return _j(service.satire_analysis(title, url, summary))

    @mcp.tool()
    def plan_episode_story(
        title: str,
        url: str,
        summary: str = "",
        angle: int = 0,
        characters: str | None = None,
        scene_id: str | None = None,
    ) -> str:
        """Director: logline + 4-act beats (word budgets, payoff, Easter Eggs, sources) + dialogue guide + brief
        for one satire angle. Saves output/ep_XXX/story_plan.json. Write the script from this plan."""
        return _j(service.story_plan(title, url, summary, angle, characters, scene_id))

    @mcp.tool()
    def get_dialogue_guide(characters: str) -> str:
        """Screenwriter: voice, personality, running gag, catchphrases and Quảng Nam words for comma-separated ids."""
        return _j(service.dialogue_guide(characters))

    @mcp.tool()
    def review_script_craft(script_json: str) -> str:
        """Critic: score the satire craft 0-100 (official sources, fact basis, phenomenon, Quảng dialect, cast,
        Easter Egg, twist, setup). ok=false below 70 or on a forbidden topic; fix the hints, then review again."""
        return _j(service.review_script(script_json))

    @mcp.tool()
    def plan_shot_actions(script_json: str) -> str:
        """Cinematographer: body action (for image-to-video) and camera (wide / closeup / cutaway) for every line.
        Set DialogueLine.action in the script to override a gesture."""
        return _j(service.shot_actions(script_json))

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
        only: str | None = None,
        ids: str | None = None,
        backend: str | None = None,
        overwrite: bool = False,
        locations: str | None = None,
        season: str | None = None,
    ) -> str:
        """Generate images. only=masters (one front-view master per character, to approve and lock) |
        model (angles, expressions, hero, all derived from the LOCKED master) | scenes | keyframes (locked character
        placed in a Hương Trà location). Unlocked characters come back in `blocked`.
        ids/locations are comma-separated; season = auto|spring_bloom|summer|winter."""
        return _j(service.generate_assets(only, ids, backend, overwrite, locations, season))

    @mcp.tool()
    def lock_character_master(character_id: str) -> str:
        """Lock an approved master image: it is never regenerated and every other image derives from it.
        Only do this after the human director approved assets/characters/<id>/model/master.png."""
        return _j(service.lock_character(character_id))

    @mcp.tool()
    def unlock_character_master(character_id: str) -> str:
        """Unlock a character so a new master can be generated (redesign). Ask the human director first."""
        return _j(service.unlock_character(character_id))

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
