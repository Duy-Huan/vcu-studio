"""WebGUI dashboard: every page answers 200, actions go through StudioService, logs stream over WebSocket."""

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from tests.helpers import FakeFfmpeg

from vcu_studio.core.job_manager import JobManager
from vcu_studio.core.lore_manager import LoreManager
from vcu_studio.engines import character_model as cm
from vcu_studio.service import StudioService
from vcu_studio.web.app import create_app

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
REPO = Path(__file__).resolve().parents[2]
SAMPLE = REPO / "tests" / "fixtures" / "sample_ep01.json"


class Probe:
    def __init__(self, free: int | None) -> None:
        self.free = free

    def free_mb(self) -> int | None:
        return self.free


class Uploader:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def upload(self, job: Any) -> None:
        self.calls.append(job.model_dump())


class Fetcher:
    def fetch(self, url: str) -> str:
        return (REPO / "tests" / "fixtures" / "sample_rss.xml").read_text(encoding="utf-8")


@pytest.fixture
def svc(root: Path, lore: LoreManager) -> StudioService:
    for loc in lore.load_bible().locations:
        (root / loc.scene_image).parent.mkdir(parents=True, exist_ok=True)
        (root / loc.scene_image).write_bytes(b"png")
    shutil.copytree(REPO / "docs", root / "docs")
    return StudioService(root, runner=FakeFfmpeg("72.5"), uploader=Uploader(), fetcher=Fetcher(), now=lambda: NOW)


@pytest.fixture
def client(root: Path, svc: StudioService) -> TestClient:
    return TestClient(create_app(root, service=svc, probe=Probe(10240), poll_sec=0.01))


def test_every_page_answers(client: TestClient) -> None:
    for path, marker in (
        ("/", "VRAM"),
        ("/episodes", "Tập đã render"),
        ("/factory", "Nhà máy phim"),
        ("/studio", "Kịch bản"),
        ("/lore", "Cậu Vàng"),
        ("/settings", "lipsync_engine"),
        ("/docs/architecture", "Kiến trúc"),
        ("/docs/user-guide", "Hướng dẫn"),
    ):
        r = client.get(path)
        assert r.status_code == 200, path
        assert marker in r.text, path
    assert "10240 MB" in client.get("/").text
    assert client.get("/docs/secrets").status_code == 404


def test_dashboard_without_gpu(root: Path, svc: StudioService) -> None:
    page = TestClient(create_app(root, service=svc, probe=Probe(None))).get("/")
    assert page.status_code == 200 and "không có GPU" in page.text


def test_lore_page_shows_lock_state(root: Path, client: TestClient) -> None:
    master = root / cm.master_path("cau_vang")
    master.parent.mkdir(parents=True)
    master.write_bytes(b"png")
    cm.lock_character(root, "cau_vang", NOW)
    text = client.get("/lore").text
    assert "đã khóa" in text and "chưa khóa" in text and "Quán Nhậu Ven Sông" in text


def test_studio_brief_validate_and_render(root: Path, client: TestClient) -> None:
    brief = client.post("/studio/brief", data={"topic": "giá vàng", "chars": "cau_vang,meo_muop", "scene": ""})
    assert brief.status_code == 200 and "output/ep_001/brief.json" in brief.text
    bad = client.post("/studio/validate", data={"script_json": "{not json"})
    assert bad.status_code == 200 and "Lỗi" in bad.text
    ok = client.post("/studio/validate", data={"script_json": SAMPLE.read_text(encoding="utf-8")})
    assert "output/ep_001/script.json" in ok.text
    render = client.post("/studio/render", data={"script_path": "output/ep_001/script.json", "dry_run": "on"})
    assert render.status_code == 200 and "đã xếp hàng" in render.text
    jobs = JobManager(root / "data" / "jobs.db").recent()
    assert jobs and jobs[0].kind == "render"  # background task ran after the response


def test_episodes_list_video_and_upload(root: Path, client: TestClient, svc: StudioService) -> None:
    assert "Chưa có tập nào" in client.get("/episodes").text
    ep = root / "output" / "ep_001"
    ep.mkdir(parents=True)
    script = json.loads(SAMPLE.read_text(encoding="utf-8"))
    (ep / "script.json").write_text(json.dumps(script, ensure_ascii=False), encoding="utf-8")
    (ep / "ep_001_final.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    (ep / "render_report.json").write_text(json.dumps({"duration_sec": 72.5}), encoding="utf-8")
    (root / "output" / "ep_002").mkdir()  # brief only, nothing rendered yet
    (root / "output" / "diagnostics").mkdir()  # not an episode folder
    page = client.get("/episodes").text
    assert script["title"] in page and "72.5" in page and "/media/1/video" in page and "chưa render" in page
    video = client.get("/media/1/video")
    assert video.status_code == 200 and video.headers["content-type"] == "video/mp4"
    assert client.get("/media/9/video").status_code == 404
    up = client.post("/episodes/1/upload", data={"caption": "Vàng lên đỉnh", "hashtags": "#vuoncua"})
    assert up.status_code == 200 and "dry-run" in up.text and "private" in up.text
    assert svc.uploader.calls == []  # type: ignore[attr-defined]  # unchecked publish box = dry run
    missing = client.post("/episodes/2/upload", data={"caption": "x", "hashtags": "", "publish": "on"})
    assert "Lỗi" in missing.text


def test_settings_update_and_doctor(client: TestClient) -> None:
    page = client.get("/settings").text
    assert "duration-policy" in page  # doctor checks are listed
    ok = client.post("/settings", data={"key": "lipsync_engine", "value": "static_zoom"})
    assert ok.status_code == 200 and "Đã lưu" in ok.text
    refused = client.post("/settings", data={"key": "duration.min_sec", "value": "45"})
    assert "Lỗi" in refused.text


def test_job_json_and_websocket_logs(root: Path, client: TestClient) -> None:
    jobs = JobManager(root / "data" / "jobs.db")
    job = jobs.create("render")
    jobs.log(job.id, "tts done")
    jobs.log(job.id, "lipsync done")
    jobs.finish(job.id, {"video": "x.mp4"})
    assert client.get(f"/jobs/{job.id}").json()["job"]["status"] == "done"
    with client.websocket_connect(f"/ws/jobs/{job.id}") as ws:
        assert ws.receive_text() == "tts done"
        assert ws.receive_text() == "lipsync done"
        assert ws.receive_text() == "[done]"
        with pytest.raises(WebSocketDisconnect):
            ws.receive_text()
    with client.websocket_connect("/ws/jobs/999") as ws:
        assert ws.receive_text() == "[job 999 not found]"


def test_websocket_follows_a_running_job(root: Path, client: TestClient) -> None:
    jobs = JobManager(root / "data" / "jobs.db")
    job = jobs.create("render")
    jobs.start(job.id)
    with client.websocket_connect(f"/ws/jobs/{job.id}") as ws:
        jobs.log(job.id, "encode 50%")
        assert ws.receive_text() == "encode 50%"
        jobs.fail(job.id, "boom")
        assert ws.receive_text() == "[failed]"


def test_serve_web_uses_uvicorn(root: Path, lore: LoreManager, monkeypatch: pytest.MonkeyPatch) -> None:
    import uvicorn

    from vcu_studio.web.app import serve_web

    seen: list[tuple[str, int]] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, host, port, log_level: seen.append((host, port)))
    serve_web(root, "0.0.0.0", 8765)
    serve_web(root, "127.0.0.1", 9000, run=lambda app, **kw: seen.append((kw["host"], kw["port"])))
    assert seen == [("0.0.0.0", 8765), ("127.0.0.1", 9000)]


class Stories:
    def episodes(self) -> list[int]:
        return list(range(1, 31))

    def paths(self) -> dict[int, str]:
        return {11: "stories/season_02/ep_011.json"}

    def load(self, episode: int) -> dict[str, Any]:
        from vcu_studio.factory.stories import StoryError

        if episode != 11:
            raise StoryError("not on the branch")
        return {"title": "Từ nhánh stories", "hook": [{"character_id": "be_na", "text": "Chào", "action": "vẫy tay"}]}


class Colab:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def run(self, cmd: list[str]) -> str:
        self.calls.append(cmd)
        return ""


def test_factory_dashboard_status_story_media_and_controls(root: Path, svc: StudioService) -> None:
    from vcu_studio.factory.service import FactoryService

    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "universe_state.json").write_text(json.dumps({"episode_count": 10}))
    colab = Colab()
    from vcu_studio.factory.colab import ColabConnector

    connector = ColabConnector(colab, root, lambda: "vcu-a100", now=lambda: 50.0, spawn=lambda work: work())  # type: ignore[arg-type]
    factory = FactoryService(root, Stories(), colab, now=lambda: 50.0, connector=connector)  # type: ignore[arg-type]
    web = TestClient(create_app(root, service=svc, probe=Probe(1), factory=factory))
    status = web.get("/api/factory").json()
    assert status["committed"] == 10 and status["factory_running"] is False and status["queue"][0]["number"] == 11
    assert status["settings"]["colab_gpu"] == "A100"
    story = web.get("/api/factory/story/11").json()
    assert story["title"] == "Từ nhánh stories" and story["lines"][0]["speaker"] == "be_na"
    assert web.get("/api/factory/story/12").status_code == 404
    assert web.get("/factory/ep/11/board").status_code == 404
    folder = root / "output" / "ep_011"
    (folder / "storyboard").mkdir(parents=True)
    (folder / "storyboard" / "storyboard.png").write_bytes(b"png")
    assert web.get("/factory/ep/11/board").content == b"png"
    assert web.get("/api/factory/ep/11/qc").json() == {}
    (folder / "qc").mkdir()
    (folder / "qc" / "qc_report.json").write_text('{"clips": []}')
    (folder / "qc" / "seg_000_ab_f1.png").write_bytes(b"frame")
    assert web.get("/api/factory/ep/11/qc").json() == {"clips": []}
    assert web.get("/factory/ep/11/frames").json() == ["seg_000_ab_f1.png"]
    assert web.get("/factory/ep/11/frame/seg_000_ab_f1.png").content == b"frame"
    assert web.get("/factory/ep/11/frame/nope.png").status_code == 404
    assert web.get("/api/factory/ep/11").json()["stage"] == "boarded"
    assert web.get("/api/factory/preflight").json() == {} and web.get("/api/factory/preflight?episode=11").json() == {}
    assert (
        "preflight" in status
        and web.get("/api/factory/ep/11/pictures").json() == []
        and web.get("/api/factory/logs").json() == []
        and web.get("/api/factory/log/render_011_gpu.log").status_code == 404
    )
    assert (
        web.post("/api/factory/pause").json() == {"paused": True} and web.get("/api/factory").json()["paused"] is True
    )
    assert web.post("/api/factory/resume").json() == {"paused": False}
    assert web.post("/api/factory/ep/11/approve").json() == {"ok": True} and (folder / ".approved").exists()
    assert web.post("/api/factory/ep/11/hold", data={"reason": "xem shot 3"}).json() == {"ok": True}
    assert web.get("/api/factory").json()["held"] == [11]
    assert web.post("/api/factory/ep/11/release").json() == {"ok": True}
    assert web.post("/api/factory/ep/11/release").json() == {"ok": False}
    order = web.post("/api/factory/produce", json={"season": 2}).json()
    assert order["episodes"] == list(range(11, 21)) and order["by"] == "web"
    assert web.post("/api/factory/produce", json={"episodes": [99]}).status_code == 400
    assert web.post("/api/factory/ep/15/cancel").json() == {"ok": True}
    assert web.post("/api/factory/ep/11/retake", data={"line": 0}).status_code == 400  # no script built yet
    assert web.post("/api/factory/settings", data={"key": "colab_min_balance", "value": "55.5"}).json() == {
        "colab_min_balance": 55.5
    }
    assert web.post("/api/factory/settings", data={"key": "local", "value": "false"}).json() == {"local": False}
    assert web.post("/api/factory/settings", data={"key": "colab_gpu", "value": "L4"}).json() == {"colab_gpu": "L4"}
    assert web.post("/api/factory/settings", data={"key": "drive_dir", "value": "/x"}).status_code == 400
    assert web.get("/api/factory/colab").json()["state"] == "idle"
    assert web.post("/api/factory/colab/connect", data={"gpu": "L4"}).json()["state"] == "ready"
    assert web.post("/api/factory/colab/connect", data={"gpu": "RTX"}).status_code == 400
    assert web.post("/api/factory/colab/cancel").json() == {"ok": True}
    assert (
        web.post("/api/factory/colab/stop").json() == {"ok": True}
        and ["vcu-colab", "stop", "-s", "vcu-a100"] in colab.calls
    )
    actions = [row["action"] for row in web.get("/api/factory/audit?limit=100").json()]
    assert actions[:2] == ["pause", "resume"] and "produce" in actions and actions[-1] == "colab_stop"
