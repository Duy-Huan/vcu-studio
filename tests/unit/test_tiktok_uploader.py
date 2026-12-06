import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from vcu_studio.config import StudioConfig
from vcu_studio.core.runner import CommandError
from vcu_studio.engines.tiktok_uploader import (
    TiktokApiBackend,
    TiktokUploaderLib,
    UploadError,
    UploadJob,
    UploadRequest,
    auth_check,
    build_description,
    upload_to_tiktok,
    write_diagnostic,
)
from vcu_studio.engines.video_editor import DurationGateError

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
FUTURE = int((NOW + timedelta(days=30)).timestamp())
PAST = int((NOW - timedelta(days=1)).timestamp())


def cookie_file(path: Path, expiry: int = FUTURE, name: str = "sessionid") -> Path:
    path.write_text(
        f"# Netscape HTTP Cookie File\n.tiktok.com\tTRUE\t/\tTRUE\t{expiry}\t{name}\tabc\n", encoding="utf-8"
    )
    return path


class Runner:
    def __init__(self, duration: str = "72.0") -> None:
        self.duration = duration

    def run(self, cmd: list[str]) -> str:
        if self.duration == "ERR":
            raise CommandError("no ffprobe")
        return self.duration


class Backend:
    def __init__(self, fail: bool = False) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail = fail

    def upload(self, job: Any) -> None:
        self.calls.append(job.model_dump())
        if self.fail:
            raise RuntimeError("captcha challenge")


@pytest.fixture
def video(tmp_path: Path) -> Path:
    p = tmp_path / "ep_001_final.mp4"
    p.write_bytes(b"x")
    return p


def req(video: Path, **kw: Any) -> UploadRequest:
    return UploadRequest(video=video, caption="Giá vàng", hashtags=["#anhemvuoncua"], **kw)


def go(root: Path, r: UploadRequest, backend: Backend | None = None, runner: Runner | None = None, **kw: Any):  # type: ignore[no-untyped-def]
    return upload_to_tiktok(
        r, cfg=StudioConfig(), root=root, runner=runner or Runner(), backend=backend or Backend(), now=NOW, **kw
    )


def test_description() -> None:
    assert build_description("Hi", ["#a", "#b"]) == "Hi #a #b #AIgenerated"
    assert build_description("Hi", ["#AIgenerated"]) == "Hi #AIgenerated"


def test_auth_check(tmp_path: Path) -> None:
    assert not auth_check(tmp_path / "none.txt", NOW).ok
    assert auth_check(cookie_file(tmp_path / "c.txt"), NOW).ok
    assert "expired" in auth_check(cookie_file(tmp_path / "c.txt", expiry=PAST), NOW).reason
    assert auth_check(cookie_file(tmp_path / "c.txt", expiry=0), NOW).ok
    assert "session" in auth_check(cookie_file(tmp_path / "c.txt", name="other"), NOW).reason
    (tmp_path / "bad.txt").write_text("just text\n")
    assert "Netscape" in auth_check(tmp_path / "bad.txt", NOW).reason
    (tmp_path / "ht.txt").write_text(f"#HttpOnly_.tiktok.com\tTRUE\t/\tTRUE\t{FUTURE}\tsessionid\tx\n")
    assert auth_check(tmp_path / "ht.txt", NOW).ok


def test_dry_run_validates_but_does_not_upload(root: Path, video: Path) -> None:
    b = Backend()
    res = go(root, req(video), b, dry_run=True)
    assert res.ok and res.dry_run and res.visibility == "private" and res.duration_sec == 72.0 and b.calls == []


def test_refuses_videos_of_one_minute_or_less(root: Path, video: Path) -> None:
    for d in ("60.0", "45.0", "15.2"):
        with pytest.raises(DurationGateError):
            go(root, req(video), dry_run=True, runner=Runner(d))


def test_public_requires_explicit_flag(root: Path, video: Path) -> None:
    with pytest.raises(UploadError, match="public"):
        go(root, req(video, visibility="public"), dry_run=True)
    assert go(root, req(video, visibility="public"), dry_run=True, allow_public=True).visibility == "public"


def test_missing_video_and_probe_error(root: Path, tmp_path: Path, video: Path) -> None:
    with pytest.raises(UploadError, match="not found"):
        go(root, req(tmp_path / "nope.mp4"), dry_run=True)
    with pytest.raises(CommandError):
        go(root, req(video), dry_run=True, runner=Runner("ERR"))


def test_description_too_long(root: Path, video: Path) -> None:
    with pytest.raises(UploadError, match="2200"):
        go(root, UploadRequest(video=video, caption="x" * 2300), dry_run=True)


def test_schedule_window_and_timezone(root: Path, video: Path) -> None:
    naive = NOW.replace(tzinfo=None) + timedelta(days=1)
    with pytest.raises(UploadError, match="timezone"):
        go(root, req(video, schedule_time=naive), dry_run=True)
    with pytest.raises(UploadError, match="20 minutes"):
        go(root, req(video, schedule_time=NOW + timedelta(minutes=5)), dry_run=True)
    with pytest.raises(UploadError, match="10 days"):
        go(root, req(video, schedule_time=NOW + timedelta(days=11)), dry_run=True)
    ok = go(root, req(video, schedule_time=NOW + timedelta(days=2)), dry_run=True)
    assert ok.schedule_time is not None and ok.schedule_time.utcoffset() == timedelta(hours=7)


def test_real_upload_calls_backend(root: Path, video: Path) -> None:
    (root / "data").mkdir(exist_ok=True)
    cookie_file(root / "data" / "tiktok_cookies.txt")
    b = Backend()
    res = go(root, req(video, schedule_time=NOW + timedelta(days=2)), b)
    assert res.ok and not res.dry_run
    call = b.calls[0]
    assert call["video"] == video and call["visibility"] == "private" and "#AIgenerated" in call["description"]
    assert call["cookies"] == root / "data" / "tiktok_cookies.txt" and call["ai_generated"] is True


def test_real_upload_requires_auth(root: Path, video: Path) -> None:
    with pytest.raises(UploadError, match="cookie"):
        go(root, req(video))


def test_backend_failure_writes_diagnostic(root: Path, video: Path) -> None:
    (root / "data").mkdir()
    cookie_file(root / "data" / "tiktok_cookies.txt")
    shots: list[Path] = []
    with pytest.raises(UploadError, match="captcha") as ei:
        upload_to_tiktok(
            req(video),
            cfg=StudioConfig(),
            root=root,
            runner=Runner(),
            backend=Backend(fail=True),
            now=NOW,
            screenshotter=shots.append,
        )
    assert "diagnostic" in str(ei.value)
    diag = next((root / "output" / "diagnostics").glob("tiktok_error_*.txt"))
    assert "captcha challenge" in diag.read_text() and len(shots) == 1


def test_write_diagnostic_without_screenshotter(root: Path) -> None:
    path = write_diagnostic(root, RuntimeError("x"), None, NOW)
    assert path.exists()


def test_lib_backend_filters_kwargs(tmp_path: Path) -> None:
    seen: dict[str, Any] = {}

    def upload_video(
        filename: str,
        description: str,
        cookies: str,
        headless: bool,
        schedule: Any = None,
        visibility: str = "everyone",
        browser: str = "chrome",
    ) -> None:
        seen.update(
            filename=filename,
            description=description,
            cookies=cookies,
            schedule=schedule,
            visibility=visibility,
            browser=browser,
        )

    b = TiktokUploaderLib(lambda n: SimpleNamespace(upload_video=upload_video))
    b.upload(
        UploadJob(
            video=tmp_path / "v.mp4",
            description="d",
            cookies=tmp_path / "c.txt",
            visibility="private",
            schedule=NOW,
            ai_generated=True,
        )
    )
    assert seen["filename"].endswith("v.mp4") and seen["visibility"] == "only_you" and seen["schedule"] == NOW
    assert seen["browser"] == "chromium"

    with pytest.raises(UploadError, match="did not accept"):
        TiktokUploaderLib(lambda n: SimpleNamespace(upload_video=lambda **k: [k])).upload(
            UploadJob(
                video=tmp_path, description="", cookies=tmp_path, visibility="public", schedule=None, ai_generated=True
            )
        )

    def missing(n: str) -> object:
        raise ImportError(n)

    with pytest.raises(UploadError, match="tiktok-uploader"):
        TiktokUploaderLib(missing).upload(
            UploadJob(
                video=tmp_path, description="", cookies=tmp_path, visibility="private", schedule=None, ai_generated=True
            )
        )


class Http:
    def __init__(self, init: dict[str, Any] | None = None) -> None:
        self.calls: list[tuple[str, str, dict[str, str], bytes | None]] = []
        self.init = init or {"data": {"upload_url": "https://up.example/x"}, "error": {"code": "ok"}}

    def __call__(self, url: str, method: str, headers: dict[str, str], body: bytes | None) -> dict[str, Any]:
        self.calls.append((url, method, headers, body))
        return self.init if url.endswith("/video/init/") else {}


def api_job(video: Path, visibility: str = "private") -> UploadJob:
    return UploadJob(
        video=video,
        description="Giá vàng #AIgenerated",
        cookies=Path("-"),
        visibility=visibility,
        schedule=None,
        ai_generated=True,
    )


def test_api_backend_posts_privately_with_the_ai_label_and_uploads_the_file(root: Path, video: Path) -> None:
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "tiktok_api.json").write_text('{"access_token": "tok"}')
    http = Http()
    TiktokApiBackend(root, http).upload(api_job(video))
    init, put = http.calls
    sent = json.loads(init[3] or b"")
    assert init[2]["Authorization"] == "Bearer tok" and sent["post_info"]["privacy_level"] == "SELF_ONLY"
    assert sent["post_info"]["is_aigc"] is True and sent["source_info"]["video_size"] == video.stat().st_size
    assert put[0] == "https://up.example/x" and put[1] == "PUT" and put[3] == video.read_bytes()
    assert put[2]["Content-Range"] == f"bytes 0-{video.stat().st_size - 1}/{video.stat().st_size}"
    TiktokApiBackend(root, http).upload(api_job(video, "public"))
    assert json.loads(http.calls[2][3] or b"")["post_info"]["privacy_level"] == "PUBLIC_TO_EVERYONE"


def test_api_backend_sends_a_big_file_in_chunks(root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from vcu_studio.engines import tiktok_uploader

    monkeypatch.setattr(tiktok_uploader, "CHUNK", 4)
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "tiktok_api.json").write_text('{"access_token": "tok"}')
    big = tmp_path / "big.mp4"
    big.write_bytes(b"0123456789")  # 10 bytes in chunks of 4: 4 + 6 (the last takes the remainder)
    http = Http()
    TiktokApiBackend(root, http).upload(api_job(big))
    puts = [c for c in http.calls if c[1] == "PUT"]
    assert [p[3] for p in puts] == [b"0123", b"456789"] and puts[1][2]["Content-Range"] == "bytes 4-9/10"


def test_api_backend_reports_a_missing_token_and_a_refusal(root: Path, video: Path) -> None:
    with pytest.raises(UploadError, match="token missing"):
        TiktokApiBackend(root, Http()).upload(api_job(video))
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "tiktok_api.json").write_text("{}")
    with pytest.raises(UploadError, match="no access_token"):
        TiktokApiBackend(root, Http()).upload(api_job(video))
    (root / "data" / "tiktok_api.json").write_text('{"access_token": "tok"}')
    refused = Http({"error": {"code": "spam_risk", "message": "not allowed"}})
    with pytest.raises(UploadError, match="not allowed"):
        TiktokApiBackend(root, refused).upload(api_job(video))


def test_the_api_backend_needs_no_cookie_file(root: Path, video: Path) -> None:
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "tiktok_api.json").write_text('{"access_token": "tok"}')
    res = go(root, req(video), TiktokApiBackend(root, Http()))  # no data/tiktok_cookies.txt: the API uses its token
    assert res.ok and res.message == "uploaded"


def test_http_json_talks_to_a_real_server_and_reads_an_empty_reply() -> None:
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from vcu_studio.engines.tiktok_uploader import http_json

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, body: bytes) -> None:
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:  # noqa: N802
            self._reply(b'{"data": {"upload_url": "u"}}')

        def do_PUT(self) -> None:  # noqa: N802
            self._reply(b"")

        def log_message(self, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=lambda: [server.handle_request() for _ in range(2)])
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    assert http_json(base, "POST", {"X": "1"}, b"{}") == {"data": {"upload_url": "u"}}
    assert http_json(base, "PUT", {}, b"x") == {}
    thread.join(5)
    server.server_close()
