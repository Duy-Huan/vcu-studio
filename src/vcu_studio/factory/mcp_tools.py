"""MCP tools that let an AI (Claude, Antigravity, Codex...) run the film factory in place of the owner.

Every tool is a thin call into FactoryService, so what an AI can do is exactly what the dashboard buttons can do, and every
write lands in the audit log under the client's name. There is deliberately no tool to upload to TikTok, to lock or unlock a
character master, to write the stories branch or to delete output."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import Context, FastMCP, Image
from mcp.types import ImageContent, TextContent

from vcu_studio.factory import alerts
from vcu_studio.factory.service import FactoryService, ServiceError
from vcu_studio.factory.settings import parse_value
from vcu_studio.factory.stories import StoryError

INSTRUCTIONS = (
    "VCU film factory: the autopilot that draws storyboards, renders, checks quality and commits the episodes of 'Anh em Vuon Cua' "
    "(scripts come from the stories branch; you do not write them). You control production; you cannot upload to TikTok, "
    "lock characters or edit stories. Tell the owner about anything strange you cannot fix with these tools."
)
FRAME_LIMIT = 6
FACTORY_TOOLS = 25


def _j(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)


def _who(ctx: Context[Any, Any, Any]) -> str:
    params = ctx.session.client_params
    return f"mcp:{params.clientInfo.name}" if params else "mcp"


def _text(data: Any) -> TextContent:
    return TextContent(type="text", text=_j(data))


def _picture(path: Path) -> ImageContent:
    return Image(path=path).to_image_content()


def _safe(call: Callable[[], Any]) -> str:
    try:
        return _j({"ok": True, **call()})
    except (ServiceError, StoryError) as exc:
        return _j({"ok": False, "error": str(exc), "code": exc.code})


def register_factory_tools(mcp: FastMCP, svc: FactoryService) -> None:
    @mcp.resource("vcu://factory/status")
    def status_resource() -> str:
        return _j(svc.status())

    @mcp.resource("vcu://factory/queue")
    def queue_resource() -> str:
        return _j(svc.status()["queue"])

    @mcp.prompt()
    def vcu_run_factory(goal: str = "keep production going and report briefly") -> str:
        return (
            f"You run the VCU film factory for the channel owner. Goal: {goal}.\n"
            "Loop: 1) factory_status. 2) If the queue is empty or the owner wants more, factory_produce (a season or up to an episode; "
            "scripts already exist on the stories branch). 3) For a new storyboard, factory_storyboard and look at the picture: wrong species, "
            "human instead of animal, wrong clothes, fire or text in the frame? Then factory_retake that line, else factory_approve if review is on. "
            "4) For a held episode read factory_episode and factory_frames, then factory_release if it is fine or factory_retake the bad shot. "
            "5) Never spend Colab units beyond colab_min_balance. 6) Finish with a short report: episodes done, held, problems you could not fix."
        )

    # ------------------------------------------------------------------ reading
    @mcp.tool()
    def factory_status() -> str:
        """Progress of the factory: committed episodes, the two lanes (local GPU, Colab), Colab units, held episodes, queue, recent events."""
        status = svc.status()
        status["queue"] = status["queue"][:12]
        return _j({"ok": True, **status, "settings": svc.settings_view()})

    @mcp.tool()
    def factory_episode(episode: int) -> str:
        """Stage of one episode (queued, scripted, boarded, rendering, rendered, held, committed), why it is held, QC report and its history."""
        return _j({"ok": True, **svc.episode(episode)})

    @mcp.tool()
    def factory_story(episode: int) -> str:
        """The script of an episode (from the stories branch, or the built one) with line numbers to use in factory_retake."""
        return _safe(lambda: svc.story(episode))

    @mcp.tool()
    def factory_storyboard(episode: int) -> list[TextContent | ImageContent]:
        """The storyboard contact sheet of an episode as a picture. Look at it before approving: right species, clothes, place?"""
        path = svc.storyboard_path(episode)
        if path is None:
            return [_text({"ok": False, "error": "no storyboard yet"})]
        return [_text({"ok": True, "episode": episode}), _picture(path)]

    @mcp.tool()
    def factory_storyboard_map(episode: int) -> str:
        """For each numbered picture of the storyboard sheet: the script `line` and `part` (line/beat) to pass to factory_retake to draw that picture again, and who speaks."""
        return _j({"ok": True, "pictures": svc.storyboard_map(episode)})

    @mcp.tool()
    def factory_frames(episode: int, clip: str | None = None) -> list[TextContent | ImageContent]:
        """Sampled frames the QC kept for the clips of an episode (up to 6), to look at a clip the QC flagged. `clip` is a name from factory_qc."""
        frames = svc.frames(episode, clip)[:FRAME_LIMIT]
        if not frames:
            return [_text({"ok": False, "error": "no QC frames yet"})]
        return [_text({"ok": True, "frames": [f.name for f in frames]}), *(_picture(f) for f in frames)]

    @mcp.tool()
    def factory_preflight(episode: int | None = None) -> str:
        """Problems found in the stories of the next episodes before any GPU is spent (unknown speaker, hook too long, bad beat, bad setup...). Give an episode for its own findings."""
        return _j({"ok": True, **svc.preflight_report(episode)})

    @mcp.tool()
    def factory_alerts(limit: int = 20) -> str:
        """What the factory flagged for a person: held episodes, low Colab units, ComfyUI restarts. Newest last."""
        return _j({"ok": True, "alerts": alerts.recent(svc.root, max(1, min(limit, 100)))})

    @mcp.tool()
    def factory_qc(episode: int) -> str:
        """The QC report of a rendered episode: for each clip the problems (broken) and warnings (look at it)."""
        return _j({"ok": True, "qc": svc.episode(episode)["qc"]})

    @mcp.tool()
    def factory_events(limit: int = 30) -> str:
        """The latest events of the factory (jobs started, failed, held, delivered)."""
        return _j({"ok": True, "events": svc.status()["events"][-max(1, min(limit, 80)) :]})

    @mcp.tool()
    def factory_audit(limit: int = 30) -> str:
        """The latest actions taken on the factory by people and AIs."""
        return _j({"ok": True, "audit": svc.audit_log(max(1, min(limit, 200)))})

    # ------------------------------------------------------------------ writing
    @mcp.tool()
    def factory_produce(
        ctx: Context[Any, Any, Any],
        episodes: list[int] | None = None,
        season: int | None = None,
        until: int | None = None,
        device: str = "auto",
    ) -> str:
        """Make these episodes first: a list, a whole season, or everything up to an episode (at most 12 per call). device: auto, gpu or colab."""
        return _safe(lambda: {"order": svc.produce(_who(ctx), episodes, season, until, device)})

    @mcp.tool()
    def factory_cancel(ctx: Context[Any, Any, Any], episode: int) -> str:
        """Take an episode out of the orders (work already running is not stopped)."""
        return _j({"ok": True, "found": svc.cancel(_who(ctx), episode)})

    @mcp.tool()
    def factory_pause(ctx: Context[Any, Any, Any]) -> str:
        """Stop starting new jobs (running ones finish)."""
        svc.pause(_who(ctx), True)
        return _j({"ok": True, "paused": True})

    @mcp.tool()
    def factory_resume(ctx: Context[Any, Any, Any]) -> str:
        """Start taking new jobs again."""
        svc.pause(_who(ctx), False)
        return _j({"ok": True, "paused": False})

    @mcp.tool()
    def factory_approve(ctx: Context[Any, Any, Any], episode: int) -> str:
        """Approve a storyboard so it is rendered (only needed when review_boards is on). Look at factory_storyboard first."""
        svc.approve(_who(ctx), episode)
        return _j({"ok": True})

    @mcp.tool()
    def factory_hold(ctx: Context[Any, Any, Any], episode: int, reason: str) -> str:
        """Keep an episode from being delivered until released, with the reason a person will read."""
        svc.hold(_who(ctx), episode, reason)
        return _j({"ok": True})

    @mcp.tool()
    def factory_release(ctx: Context[Any, Any, Any], episode: int) -> str:
        """Let a held episode go on (the factory retries or delivers it). Look at its QC and frames first."""
        return _j({"ok": True, "released": svc.release(_who(ctx), episode)})

    @mcp.tool()
    def factory_retake(
        ctx: Context[Any, Any, Any], episode: int, line: int, part: str = "line", staging: str = ""
    ) -> str:
        """Draw one shot again: `line` is the line number from factory_story, `part` is 'line' or 'beat'. At most 3 retakes per shot.
        `staging` (optional, English) replaces how the shot is staged, to correct what was wrong in the picture (e.g. 'only the cat, standing at the counter')."""
        return _safe(lambda: {"retake": svc.retake(_who(ctx), episode, line, part, staging or None)})

    @mcp.tool()
    def factory_set_action(ctx: Context[Any, Any, Any], episode: int, line: int, action: str) -> str:
        """Change what the speaker of `line` does (one short English sentence that matches the dialogue) in the built script, before it is drawn. The dialogue itself is never changed here."""
        return _safe(lambda: {"set_action": svc.set_action(_who(ctx), episode, line, action)})

    @mcp.tool()
    def factory_set(ctx: Context[Any, Any, Any], key: str, value: str) -> str:
        """Change a setting: last_episode, local, colab, colab_gpu (T4/L4/G4/A100/H100), review_boards, board_ahead, colab_min_balance."""
        return _safe(lambda: {"set": svc.set_setting(_who(ctx), key, parse_value(value))})

    @mcp.tool()
    def factory_colab_status() -> str:
        """The Colab connection: whether a GPU session is open (and which GPU), what a connection attempt is waiting for, and the units."""
        return _j({"ok": True, **svc.colab_status()})

    @mcp.tool()
    def factory_colab_usage() -> str:
        """Compute units: balance, rate per hour, spent in 24 h, hours and episodes left until the minimum balance, cost per episode."""
        return _j({"ok": True, **svc.colab_usage()})

    @mcp.tool()
    def factory_colab_connect(ctx: Context[Any, Any, Any], gpu: str = "") -> str:
        """Ask Google for a Colab GPU session (T4, L4, G4, A100). It runs in the background and may take minutes (503 = no free GPU, it keeps trying): poll factory_colab_status. Costs units while open; refused under colab_min_balance."""
        return _safe(lambda: {"colab": svc.colab_connect(_who(ctx), gpu or None)})

    @mcp.tool()
    def factory_colab_stop(ctx: Context[Any, Any, Any]) -> str:
        """Close the kept Colab session now so it stops costing units (the factory rents it again when it needs it)."""
        return _j({"ok": True, "stopped": svc.colab_stop(_who(ctx))})


def create_factory_server(svc: FactoryService) -> FastMCP:
    """The server for the HTTP endpoint: factory tools only, nothing of the studio."""
    mcp = FastMCP("vcu-factory", instructions=INSTRUCTIONS, stateless_http=True)
    register_factory_tools(mcp, svc)
    return mcp
