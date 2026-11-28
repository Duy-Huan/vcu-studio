from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from vcu_studio.config import StudioConfig
from vcu_studio.core.runner import CommandError
from vcu_studio.engines.tiktok_uploader import (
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
        filename: str, description: str, cookies: str, headless: bool, schedule: Any = None, visibility: str = "private"
    ) -> None:
        seen.update(
            filename=filename, description=description, cookies=cookies, schedule=schedule, visibility=visibility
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
    assert seen["filename"].endswith("v.mp4") and seen["visibility"] == "private" and seen["schedule"] == NOW

    def missing(n: str) -> object:
        raise ImportError(n)

    with pytest.raises(UploadError, match="tiktok-uploader"):
        TiktokUploaderLib(missing).upload(
            UploadJob(
                video=tmp_path, description="", cookies=tmp_path, visibility="private", schedule=None, ai_generated=True
            )
        )
