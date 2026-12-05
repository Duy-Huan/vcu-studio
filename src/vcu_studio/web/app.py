"""WebGUI dashboard (FastAPI + Jinja2 + HTMX): a thin shell over StudioService, like the CLI and MCP server.

Pages: / (VRAM + jobs + live logs), /episodes, /studio, /lore, /settings, /docs/<name>.
Long work (render) runs as a background task and is followed over the WebSocket /ws/jobs/<id>.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, Form, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from vcu_studio.config import load_config
from vcu_studio.core.docs_check import DOC_NAMES
from vcu_studio.core.doctor import run_doctor
from vcu_studio.core.job_manager import JobManager
from vcu_studio.core.lore_manager import LoreManager
from vcu_studio.core.runner import SubprocessRunner
from vcu_studio.core.vram_guard import NvmlProbe, VramProbe
from vcu_studio.engines import character_model as cm
from vcu_studio.factory import auth
from vcu_studio.factory.mcp_tools import create_factory_server
from vcu_studio.factory.service import FactoryService, ServiceError
from vcu_studio.factory.settings import parse_value as parse_setting
from vcu_studio.factory.stories import StoryCatalog, StoryError
from vcu_studio.service import StudioService

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
EPISODE_DIR = re.compile(r"^ep_(\d{3})$")
FINISHED = ("done", "failed")


class ProduceOrder(BaseModel):
    """What to make first: some episodes, a whole season, or everything up to an episode."""

    episodes: list[int] | None = None
    season: int | None = None
    until: int | None = None
    device: str = "auto"


def _episode_files(root: Path, episode: int) -> tuple[Path, Path]:
    folder = root / "output" / f"ep_{episode:03d}"
    return folder, folder / f"ep_{episode:03d}_final.mp4"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def list_episodes(root: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    folder = root / "output"
    for path in sorted(folder.iterdir()) if folder.exists() else []:
        match = EPISODE_DIR.match(path.name)
        if not match or not path.is_dir():
            continue
        number = int(match.group(1))
        script = _read_json(path / "script.json")
        _, video = _episode_files(root, number)
        out.append(
            {
                "number": number,
                "title": script.get("title", path.name),
                "caption": script.get("caption", ""),
                "hashtags": " ".join(script.get("hashtags", [])),
                "video": video.exists(),
                "duration": _read_json(path / "render_report.json").get("duration_sec"),
            }
        )
    return out


def create_app(
    root: Path,
    service: StudioService | None = None,
    probe: VramProbe | None = None,
    poll_sec: float = 1.0,
    catalog: StoryCatalog | None = None,
    factory: FactoryService | None = None,
) -> FastAPI:
    svc = service or StudioService(root)
    gpu = probe or NvmlProbe()
    factory = factory or FactoryService(
        root, catalog or StoryCatalog(SubprocessRunner(), repo=root), SubprocessRunner()
    )
    factory_mcp = create_factory_server(factory)
    factory_mcp.settings.streamable_http_path = "/mcp"
    mcp_app = factory_mcp.streamable_http_app()  # created first: it makes the session manager the lifespan runs
    auth.ensure_token(root)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with factory_mcp.session_manager.run():
            yield

    app = FastAPI(title="VCU Studio", docs_url=None, redoc_url=None, lifespan=lifespan)

    def jobs() -> JobManager:
        return JobManager(root / "data" / "jobs.db")

    def page(request: Request, name: str, **context: Any) -> HTMLResponse:
        return TEMPLATES.TemplateResponse(request, name, {"active": name.removesuffix(".html"), **context})

    def result(request: Request, outcome: dict[str, Any], ok_text: str) -> HTMLResponse:
        return TEMPLATES.TemplateResponse(request, "_result.html", {"r": outcome, "ok_text": ok_text})

    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request) -> HTMLResponse:
        return page(request, "index.html", vram=gpu.free_mb(), jobs=jobs().recent(15))

    @app.get("/jobs/{job_id}")
    def job(job_id: int) -> dict[str, Any]:
        return svc.job_status(job_id)

    @app.websocket("/ws/jobs/{job_id}")
    async def job_logs(ws: WebSocket, job_id: int) -> None:
        await ws.accept()
        manager, cursor = jobs(), 0
        if manager.get(job_id) is None:
            await ws.send_text(f"[job {job_id} not found]")
            await ws.close()
            return

        async def flush(after: int) -> int:
            for log_id, line in manager.logs(job_id, after):
                await ws.send_text(line)
                after = log_id
            return after

        while True:
            current = manager.get(job_id)
            cursor = await flush(cursor)
            if current is not None and current.status in FINISHED:
                await flush(cursor)  # lines written between the status read and the flush
                await ws.send_text(f"[{current.status}]")
                await ws.close()
                return
            await asyncio.sleep(poll_sec)

    @app.get("/episodes", response_class=HTMLResponse)
    def episodes(request: Request) -> HTMLResponse:
        return page(request, "episodes.html", episodes=list_episodes(root))

    @app.get("/media/{episode}/video")
    def video(episode: int) -> FileResponse:
        _, path = _episode_files(root, episode)
        if not path.exists():
            raise HTTPException(404, "video not rendered")
        return FileResponse(path, media_type="video/mp4")

    @app.post("/episodes/{episode}/upload", response_class=HTMLResponse)
    def upload(
        request: Request, episode: int, caption: str = Form(...), hashtags: str = Form(""), publish: bool = Form(False)
    ) -> HTMLResponse:
        _, path = _episode_files(root, episode)
        outcome = svc.upload(str(path), caption, hashtags, None, None, False, not publish)
        mode = "đã đăng" if publish else "dry-run"
        return result(request, outcome, f"{mode} · {outcome.get('visibility', 'private')}")

    @app.get("/studio", response_class=HTMLResponse)
    def studio(request: Request) -> HTMLResponse:
        bible = LoreManager(root, load_config(root).duration).load_bible()
        return page(request, "studio.html", characters=bible.characters, locations=bible.locations)

    @app.post("/studio/brief", response_class=HTMLResponse)
    def brief(request: Request, topic: str = Form(""), chars: str = Form(""), scene: str = Form("")) -> HTMLResponse:
        outcome = svc.brief(topic or None, chars or None, scene or None)
        return TEMPLATES.TemplateResponse(request, "_brief.html", {"r": outcome})

    @app.post("/studio/validate", response_class=HTMLResponse)
    def validate(request: Request, script_json: str = Form(...)) -> HTMLResponse:
        outcome = svc.save_script(script_json)
        return result(request, outcome, f"Hợp lệ · đã lưu {outcome.get('path', '')}")

    @app.post("/studio/render", response_class=HTMLResponse)
    def render(
        request: Request, tasks: BackgroundTasks, script_path: str = Form(...), dry_run: bool = Form(False)
    ) -> HTMLResponse:
        tasks.add_task(svc.produce, script_path, dry_run)
        return result(request, {"ok": True}, f"Render đã xếp hàng ({'dry-run' if dry_run else 'GPU'}): {script_path}")

    @app.get("/lore", response_class=HTMLResponse)
    def lore(request: Request) -> HTMLResponse:
        lm = LoreManager(root, load_config(root).duration)
        locks = cm.load_locks(root)
        return page(request, "lore.html", bible=lm.load_bible(), state=lm.load_state(), locks=locks)

    @app.get("/settings", response_class=HTMLResponse)
    def settings(request: Request) -> HTMLResponse:
        cfg = load_config(root).model_dump(mode="json")
        return page(
            request, "settings.html", config=json.dumps(cfg, indent=2, ensure_ascii=False), checks=run_doctor(root)
        )

    @app.post("/settings", response_class=HTMLResponse)
    def update(request: Request, key: str = Form(...), value: str = Form(...)) -> HTMLResponse:
        return result(request, svc.update_config(key, value), f"Đã lưu {key} = {value}")

    # ------------------------------------------------------------- film factory
    def refuse(exc: Exception) -> HTTPException:
        return HTTPException(400, str(exc))

    @app.get("/factory", response_class=HTMLResponse)
    def factory_page(request: Request) -> HTMLResponse:
        return page(request, "factory.html")

    @app.get("/api/factory")
    def factory_status() -> dict[str, Any]:
        return factory.status() | {"settings": factory.settings_view()}

    @app.get("/api/factory/story/{episode}")
    def factory_story(episode: int) -> dict[str, Any]:
        try:
            return factory.story(episode)
        except StoryError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.get("/api/factory/ep/{episode}")
    def factory_episode(episode: int) -> dict[str, Any]:
        return factory.episode(episode)

    @app.get("/factory/ep/{episode}/board")
    def factory_board(episode: int) -> FileResponse:
        path = factory.storyboard_path(episode)
        if path is None:
            raise HTTPException(404, "no storyboard yet")
        return FileResponse(path, media_type="image/png")

    @app.get("/api/factory/ep/{episode}/pictures")
    def factory_pictures(episode: int) -> list[dict[str, Any]]:
        return factory.storyboard_map(episode)

    @app.get("/factory/ep/{episode}/frames")
    def factory_frames(episode: int) -> list[str]:
        return [p.name for p in factory.frames(episode)]

    @app.get("/factory/ep/{episode}/frame/{name}")
    def factory_frame(episode: int, name: str) -> FileResponse:
        match = [p for p in factory.frames(episode) if p.name == name]
        if not match:
            raise HTTPException(404, "no such frame")
        return FileResponse(match[0], media_type="image/png")

    @app.get("/api/factory/ep/{episode}/qc")
    def factory_qc(episode: int) -> dict[str, Any]:
        return factory.episode(episode)["qc"] or {}

    @app.get("/api/factory/preflight")
    def factory_preflight(episode: int | None = None) -> dict[str, Any]:
        return factory.preflight_report(episode)

    @app.get("/api/factory/logs")
    def factory_logs() -> list[str]:
        return factory.job_logs()

    @app.get("/api/factory/log/{name}")
    def factory_log(name: str) -> dict[str, str]:
        try:
            return {"name": name, "text": factory.job_log(name)}
        except ServiceError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.get("/api/factory/audit")
    def factory_audit(limit: int = 50) -> list[dict[str, Any]]:
        return factory.audit_log(limit)

    @app.post("/api/factory/pause")
    def factory_pause() -> dict[str, bool]:
        factory.pause("web", True)
        return {"paused": True}

    @app.post("/api/factory/resume")
    def factory_resume() -> dict[str, bool]:
        factory.pause("web", False)
        return {"paused": False}

    @app.post("/api/factory/produce")
    def factory_produce(order: ProduceOrder) -> dict[str, Any]:
        try:
            return factory.produce("web", order.episodes, order.season, order.until, order.device)
        except ServiceError as exc:
            raise refuse(exc) from exc

    @app.post("/api/factory/ep/{episode}/cancel")
    def factory_cancel(episode: int) -> dict[str, bool]:
        return {"ok": factory.cancel("web", episode)}

    @app.post("/api/factory/ep/{episode}/approve")
    def factory_approve(episode: int) -> dict[str, bool]:
        factory.approve("web", episode)
        return {"ok": True}

    @app.post("/api/factory/ep/{episode}/release")
    def factory_release(episode: int) -> dict[str, bool]:
        return {"ok": factory.release("web", episode)}

    @app.post("/api/factory/ep/{episode}/hold")
    def factory_hold(episode: int, reason: str = Form("held from the dashboard")) -> dict[str, bool]:
        factory.hold("web", episode, reason)
        return {"ok": True}

    @app.post("/api/factory/ep/{episode}/retake")
    def factory_retake(episode: int, line: int = Form(...), part: str = Form("line")) -> dict[str, Any]:
        try:
            return factory.retake("web", episode, line, part)
        except ServiceError as exc:
            raise refuse(exc) from exc

    @app.post("/api/factory/settings")
    def factory_set(key: str = Form(...), value: str = Form(...)) -> dict[str, Any]:
        try:
            return factory.set_setting("web", key, parse_setting(value))
        except ServiceError as exc:
            raise refuse(exc) from exc

    @app.get("/api/factory/colab")
    def factory_colab() -> dict[str, Any]:
        return factory.colab_status()

    @app.post("/api/factory/colab/connect")
    def factory_colab_connect(gpu: str = Form("")) -> dict[str, Any]:
        try:
            return factory.colab_connect("web", gpu or None)
        except ServiceError as exc:
            raise refuse(exc) from exc

    @app.post("/api/factory/colab/cancel")
    def factory_colab_cancel() -> dict[str, bool]:
        factory.colab_cancel("web")
        return {"ok": True}

    @app.post("/api/factory/colab/stop")
    def factory_colab_stop() -> dict[str, bool]:
        return {"ok": factory.colab_stop("web")}

    @app.get("/api/factory/connect")
    def factory_connect(request: Request) -> dict[str, Any]:
        url = str(request.base_url).rstrip("/") + "/mcp"
        return {"url": url, "snippets": auth.snippets(url, "<TOKEN>")}

    @app.post("/api/factory/connect/token")
    def factory_token(request: Request, rotate: bool = Form(False)) -> dict[str, Any]:
        """Show the MCP token (or issue a new one, which stops every connected AI until it is given the new token)."""
        token = auth.ensure_token(root, rotate)
        if rotate:
            factory.audit("web", "rotate_token")
        url = str(request.base_url).rstrip("/") + "/mcp"
        return {"url": url, "token": token, "snippets": auth.snippets(url, token)}

    @app.get("/docs/{name}", response_class=HTMLResponse)
    def docs(name: str) -> HTMLResponse:
        path = root / "docs" / f"{name}.html"
        if name not in DOC_NAMES or not path.exists():
            raise HTTPException(404, "unknown document")
        return HTMLResponse(path.read_text(encoding="utf-8"))

    app.mount(
        "/", auth.BearerAuth(mcp_app, root)
    )  # last: the MCP endpoint answers /mcp, everything else is the pages above
    return app


def serve_web(root: Path, host: str, port: int, run: Callable[..., Any] | None = None) -> None:
    """Run the dashboard with uvicorn (injected in tests)."""
    if run is None:
        import uvicorn

        run = uvicorn.run
    run(create_app(root), host=host, port=port, log_level="info")
