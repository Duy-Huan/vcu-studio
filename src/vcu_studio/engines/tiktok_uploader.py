"""TikTok publisher: safe defaults (private, AI label), > 1 minute gate, cookie auth check, diagnostics."""

from __future__ import annotations

import importlib
import inspect
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import BaseModel

from vcu_studio.config import StudioConfig
from vcu_studio.core.runner import Runner
from vcu_studio.engines.video_editor import enforce_gate, probe_duration

COOKIE_NAMES = {"sessionid", "sid_tt"}
VN_TZ = timezone(timedelta(hours=7))
MIN_SCHEDULE = timedelta(minutes=20)
MAX_SCHEDULE = timedelta(days=10)
MAX_DESCRIPTION = 2200
AI_TAG = "#AIgenerated"


class UploadError(Exception):
    pass


class UploadRequest(BaseModel):
    video: Path
    caption: str
    hashtags: list[str] = []
    visibility: Literal["private", "public"] = "private"
    schedule_time: datetime | None = None


class UploadResult(BaseModel):
    ok: bool
    dry_run: bool
    message: str
    description: str
    visibility: str
    duration_sec: float
    schedule_time: datetime | None = None


class AuthStatus(BaseModel):
    ok: bool
    reason: str


class UploadJob(BaseModel):
    video: Path
    description: str
    cookies: Path
    visibility: str
    schedule: datetime | None
    ai_generated: bool


class UploaderBackend(Protocol):
    def upload(self, job: UploadJob) -> None: ...


def build_description(caption: str, hashtags: list[str]) -> str:
    tags = list(hashtags)
    if not any(t.lower() == AI_TAG.lower() for t in tags):
        tags.append(AI_TAG)
    return " ".join([caption, *tags])


def auth_check(cookies: Path, now: datetime) -> AuthStatus:
    if not cookies.exists():
        return AuthStatus(ok=False, reason=f"cookie file missing: {cookies}")
    rows = []
    for line in cookies.read_text(encoding="utf-8").splitlines():
        if line.strip() and (not line.startswith("#") or line.startswith("#HttpOnly_")):
            fields = line.split("\t")
            if len(fields) == 7:
                rows.append(fields)
    if not rows:
        return AuthStatus(ok=False, reason="not a Netscape cookie file (need 7 tab-separated fields)")
    session = [r for r in rows if r[5] in COOKIE_NAMES]
    if not session:
        return AuthStatus(ok=False, reason="no TikTok session cookie (sessionid / sid_tt) found")
    expiry = int(session[0][4])
    if expiry != 0 and expiry < now.timestamp():
        return AuthStatus(ok=False, reason="session cookie expired - export fresh cookies")
    return AuthStatus(ok=True, reason="session cookie present")


def write_diagnostic(root: Path, exc: Exception, screenshotter: Callable[[Path], None] | None, now: datetime) -> Path:
    folder = root / "output" / "diagnostics"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = now.strftime("%Y%m%d_%H%M%S")
    path = folder / f"tiktok_error_{stamp}.txt"
    path.write_text(f"{type(exc).__name__}: {exc}\n", encoding="utf-8")
    if screenshotter is not None:
        screenshotter(folder / f"tiktok_error_{stamp}.png")
    return path


class TiktokUploaderLib:
    """Wraps the `tiktok-uploader` package (Playwright); passes only kwargs its version supports."""

    def __init__(self, loader: Callable[[str], Any] = importlib.import_module) -> None:
        self.loader = loader

    def upload(self, job: UploadJob) -> None:
        try:
            module = self.loader("tiktok_uploader.upload")
        except ImportError as exc:
            raise UploadError("tiktok-uploader is not installed (pip install 'vcu-studio[gpu]')") from exc
        params = inspect.signature(module.upload_video).parameters
        candidates: dict[str, Any] = {
            "filename": str(job.video),
            "description": job.description,
            "cookies": str(job.cookies),
            "headless": True,
            "visibility": job.visibility,
            "schedule": job.schedule,
            "ai_generated": job.ai_generated,
        }
        module.upload_video(**{k: v for k, v in candidates.items() if k in params})


def upload_to_tiktok(
    req: UploadRequest,
    *,
    cfg: StudioConfig,
    root: Path,
    runner: Runner,
    backend: UploaderBackend,
    now: datetime,
    dry_run: bool = False,
    allow_public: bool = False,
    screenshotter: Callable[[Path], None] | None = None,
) -> UploadResult:
    if req.visibility == "public" and not allow_public:
        raise UploadError("public posting requires the explicit --public flag")
    if not req.video.exists():
        raise UploadError(f"video not found: {req.video}")
    duration = probe_duration(runner, req.video)
    enforce_gate(cfg.duration, duration)  # every video must be longer than 1 minute
    description = build_description(req.caption, req.hashtags)
    if len(description) > MAX_DESCRIPTION:
        raise UploadError(f"description exceeds {MAX_DESCRIPTION} characters")
    schedule = req.schedule_time
    if schedule is not None:
        if schedule.tzinfo is None:
            raise UploadError("schedule_time needs a timezone (use +07:00)")
        if schedule - now < MIN_SCHEDULE:
            raise UploadError("scheduled time must be at least 20 minutes ahead")
        if schedule - now > MAX_SCHEDULE:
            raise UploadError("scheduled time must be within 10 days")
        schedule = schedule.astimezone(VN_TZ)
    common = dict(description=description, visibility=req.visibility, duration_sec=duration, schedule_time=schedule)
    if dry_run:
        return UploadResult(ok=True, dry_run=True, message="dry-run: validated, nothing uploaded", **common)
    cookies = root / "data" / "tiktok_cookies.txt"
    status = auth_check(cookies, now)
    if not status.ok:
        raise UploadError(status.reason)
    try:
        backend.upload(
            UploadJob(
                video=req.video,
                description=description,
                cookies=cookies,
                visibility=req.visibility,
                schedule=schedule,
                ai_generated=True,
            )
        )
    except Exception as exc:
        path = write_diagnostic(root, exc, screenshotter, now)
        raise UploadError(f"upload failed: {exc} (diagnostic: {path})") from exc
    return UploadResult(ok=True, dry_run=False, message="uploaded", **common)
