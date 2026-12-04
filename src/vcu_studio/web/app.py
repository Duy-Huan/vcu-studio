"""WebGUI dashboard (FastAPI + Jinja2 + HTMX): a thin shell over StudioService, like the CLI and MCP server.

Pages: / (VRAM + jobs + live logs), /episodes, /studio, /lore, /settings, /docs/<name>.
Long work (render) runs as a background task and is followed over the WebSocket /ws/jobs/<id>.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, Form, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.templating import Jinja2Templates

from vcu_studio.config import load_config
from vcu_studio.core.docs_check import DOC_NAMES
from vcu_studio.core.doctor import run_doctor
from vcu_studio.core.job_manager import JobManager
from vcu_studio.core.lore_manager import LoreManager
from vcu_studio.core.runner import SubprocessRunner
from vcu_studio.core.vram_guard import NvmlProbe, VramProbe
from vcu_studio.engines import character_model as cm
from vcu_studio.factory import control
from vcu_studio.factory.stories import StoryCatalog, StoryError
from vcu_studio.service import StudioService

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
EPISODE_DIR = re.compile(r"^ep_(\d{3})$")
FINISHED = ("done", "failed")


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
) -> FastAPI:
    svc = service or StudioService(root)
    gpu = probe or NvmlProbe()
    app = FastAPI(title="VCU Studio", docs_url=None, redoc_url=None)
    stories = catalog or StoryCatalog(SubprocessRunner(), repo=root)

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
    @app.get("/factory", response_class=HTMLResponse)
    def factory_page(request: Request) -> HTMLResponse:
        return page(request, "factory.html")

    @app.get("/api/factory")
    def factory_status() -> dict[str, Any]:
        return control.snapshot(root, load_config(root).factory)

    @app.get("/api/factory/story/{episode}")
    def factory_story(episode: int) -> dict[str, Any]:
        try:
            return control.story_preview(root, episode, stories)
        except StoryError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.get("/factory/ep/{episode}/board")
    def factory_board(episode: int) -> FileResponse:
        path = _episode_files(root, episode)[0] / "storyboard" / "storyboard.png"
        if not path.exists():
            raise HTTPException(404, "no storyboard yet")
        return FileResponse(path, media_type="image/png")

    @app.get("/api/factory/ep/{episode}/qc")
    def factory_qc(episode: int) -> dict[str, Any]:
        return _read_json(_episode_files(root, episode)[0] / "qc" / "qc_report.json")

    @app.post("/api/factory/pause")
    def factory_pause() -> dict[str, bool]:
        control.set_paused(root, True)
        return {"paused": True}

    @app.post("/api/factory/resume")
    def factory_resume() -> dict[str, bool]:
        control.set_paused(root, False)
        return {"paused": False}

    @app.post("/api/factory/ep/{episode}/approve")
    def factory_approve(episode: int) -> dict[str, bool]:
        control.approve(root, episode)
        return {"ok": True}

    @app.post("/api/factory/ep/{episode}/release")
    def factory_release(episode: int) -> dict[str, bool]:
        return {"ok": control.release(root, episode)}

    @app.post("/api/factory/ep/{episode}/hold")
    def factory_hold(episode: int, reason: str = Form("held from the dashboard")) -> dict[str, bool]:
        control.put_hold(root, episode, reason)
        return {"ok": True}

    @app.get("/docs/{name}", response_class=HTMLResponse)
    def docs(name: str) -> HTMLResponse:
        path = root / "docs" / f"{name}.html"
        if name not in DOC_NAMES or not path.exists():
            raise HTTPException(404, "unknown document")
        return HTMLResponse(path.read_text(encoding="utf-8"))

    return app


def serve_web(root: Path, host: str, port: int, run: Callable[..., Any] | None = None) -> None:
    """Run the dashboard with uvicorn (injected in tests)."""
    if run is None:
        import uvicorn

        run = uvicorn.run
    run(create_app(root), host=host, port=port, log_level="info")
