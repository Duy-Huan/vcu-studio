"""StudioService: the single orchestration layer behind the MCP server (and reusable by CLI / WebGUI)."""

from __future__ import annotations

import functools
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ParamSpec

from vcu_studio.config import load_config, project_root, save_config, set_config_value
from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.core.job_manager import JobManager
from vcu_studio.core.lore_manager import LoreManager
from vcu_studio.core.runner import Runner, SubprocessRunner
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines import character_model, image_gen, news_scraper
from vcu_studio.engines.news_scraper import FeedFetcher
from vcu_studio.engines.pipeline import prepare_render
from vcu_studio.engines.script_builder import (
    build_director_brief,
    render_brief_prompt,
    script_to_commit,
    validate_and_save_script,
)
from vcu_studio.engines.tiktok_uploader import TiktokUploaderLib, UploaderBackend, UploadRequest, upload_to_tiktok
from vcu_studio.engines.video_editor import probe_duration

P = ParamSpec("P")


def safe(fn: Callable[P, dict[str, Any]]) -> Callable[P, dict[str, Any]]:
    """Tool boundary: never raise, always return {"ok": bool, ...} with a machine-readable code."""

    @functools.wraps(fn)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> dict[str, Any]:
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            return {"ok": False, "error": str(exc), "code": getattr(exc, "code", type(exc).__name__)}

    return wrapper


def _now() -> datetime:
    return datetime.now(UTC)


class StudioService:
    def __init__(
        self,
        root: Path | None = None,
        runner: Runner | None = None,
        uploader: UploaderBackend | None = None,
        fetcher: FeedFetcher | None = None,
        now: Callable[[], datetime] = _now,
    ) -> None:
        self.root = root or project_root()
        self.runner = runner or SubprocessRunner()
        self.uploader = uploader or TiktokUploaderLib()
        self.fetcher = fetcher or news_scraper.default_fetcher()
        self.now = now

    # ---------------------------------------------------------------- helpers
    def _lore(self) -> LoreManager:
        return LoreManager(self.root, load_config(self.root).duration)

    def _jobs(self) -> JobManager:
        return JobManager(self.root / "data" / "jobs.db", now=self.now)

    # ------------------------------------------------------------------ tools
    @safe
    def news(self, limit: int = 8) -> dict[str, Any]:
        result = news_scraper.fetch_news(self.fetcher, limit=limit)
        return {"ok": True, "items": [i.model_dump() for i in result.items], "errors": result.errors}

    @safe
    def brief(
        self,
        topic: str | None = None,
        characters: str | None = None,
        scene_id: str | None = None,
        use_news: bool = False,
    ) -> dict[str, Any]:
        cfg, lm = load_config(self.root), self._lore()
        items = news_scraper.fetch_news(self.fetcher).items if use_news else None
        brief = build_director_brief(
            lm.load_bible(),
            lm.load_state(),
            cfg.duration,
            topic=topic or None,
            news=items,
            characters=characters.split(",") if characters else None,
            scene_id=scene_id or None,
            root=self.root,
        )
        path = self.root / "output" / f"ep_{brief.episode:03d}" / "brief.json"
        atomic_write_text(path, brief.model_dump_json(indent=2) + "\n")
        return {
            "ok": True,
            "brief": brief.model_dump(mode="json"),
            "prompt": render_brief_prompt(brief),
            "path": str(path.relative_to(self.root)),
        }

    @safe
    def save_script(self, script_json: str) -> dict[str, Any]:
        cfg, lm = load_config(self.root), self._lore()
        r = validate_and_save_script(script_json, lm.load_bible(), lm.load_state(), cfg.duration, self.root)
        return {
            "ok": r.ok,
            "errors": [e.model_dump() for e in r.errors],
            "estimated_seconds": r.estimated_seconds,
            "word_count": r.word_count,
            "path": str(r.path) if r.path else None,
        }

    @safe
    def produce(self, script_path: str, dry_run: bool = False) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            pipeline, script, target, episode = prepare_render(self.root, self.runner, Path(script_path), dry_run, None)
            return pipeline.render(script, target, episode).model_dump(mode="json")

        job = self._jobs().run("render", work)
        return {
            "ok": job.status == "done",
            "job_id": job.id,
            "status": job.status,
            "result": job.result,
            "error": job.error,
        }

    @safe
    def commit_lore(self, script_path: str, video_path: str) -> dict[str, Any]:
        script = EpisodeScript.model_validate_json(Path(script_path).read_text(encoding="utf-8"))
        seconds = probe_duration(self.runner, Path(video_path))
        state = self._lore().commit_episode(script_to_commit(script, seconds))
        return {"ok": True, "episode": state.episode_count, "phase": state.current_phase, "duration_sec": seconds}

    @safe
    def upload(
        self,
        video_path: str,
        caption: str,
        hashtags: str = "",
        visibility: str | None = None,
        schedule_time: str | None = None,
        allow_public: bool = False,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        cfg = load_config(self.root)
        req = UploadRequest(
            video=Path(video_path),
            caption=caption,
            hashtags=re.findall(r"#\w+", hashtags),
            visibility=visibility or cfg.tiktok_visibility,
            schedule_time=datetime.fromisoformat(schedule_time) if schedule_time else None,
        )
        result = upload_to_tiktok(
            req,
            cfg=cfg,
            root=self.root,
            runner=self.runner,
            backend=self.uploader,
            now=self.now(),
            dry_run=dry_run,
            allow_public=allow_public,
        )
        return result.model_dump(mode="json")

    @safe
    def job_status(self, job_id: int) -> dict[str, Any]:
        jobs = self._jobs()
        job = jobs.get(job_id)
        if job is None:
            return {"ok": False, "error": f"job {job_id} not found", "code": "JOB_NOT_FOUND"}
        return {"ok": True, "job": job.model_dump(), "logs": [line for _, line in jobs.logs(job_id)]}

    @safe
    def update_config(self, key: str, value: str) -> dict[str, Any]:
        cfg = set_config_value(load_config(self.root), key, value)
        save_config(self.root, cfg)
        return {"ok": True, "config": cfg.model_dump(mode="json")}

    @safe
    def generate_assets(
        self,
        only: str | None = None,
        ids: str | None = None,
        backend: str | None = None,
        overwrite: bool = False,
        locations: str | None = None,
        season: str | None = None,
    ) -> dict[str, Any]:
        cfg = load_config(self.root)
        resolved = image_gen.resolve_season(season or cfg.season, self.now().month)
        requests = image_gen.build_requests(
            self._lore().load_bible(),
            only=only or None,
            ids=ids.split(",") if ids else None,
            locations=locations.split(",") if locations else None,
            season=resolved,
        )
        name = backend or cfg.image_backend
        engine = image_gen.make_backend(name, self.root, cfg)
        results = image_gen.generate_assets(requests, engine, self.root, overwrite=overwrite)
        made = sum(1 for r in results if r.generated)
        blocked = sorted({r.request.id for r in results if r.blocked})
        skipped = len(results) - made - sum(1 for r in results if r.blocked)
        return {
            "ok": True,
            "backend": name,
            "season": resolved,
            "generated": made,
            "skipped": skipped,
            "blocked": blocked,
        }

    @safe
    def lock_character(self, character_id: str) -> dict[str, Any]:
        """Approve a character's master: from now on it is never regenerated and everything derives from it."""
        if character_id not in {c.id for c in self._lore().load_bible().characters}:
            raise character_model.CharacterLockError(f"unknown character: {character_id}")
        lock = character_model.lock_character(self.root, character_id, self.now())
        return {"ok": True, "id": character_id, "lock": lock.model_dump()}

    @safe
    def unlock_character(self, character_id: str) -> dict[str, Any]:
        return {"ok": True, "id": character_id, "unlocked": character_model.unlock_character(self.root, character_id)}

    @safe
    def character_locks(self) -> dict[str, Any]:
        locks = character_model.load_locks(self.root)
        return {"ok": True, "locks": {cid: lock.model_dump() for cid, lock in locks.items()}}

    # -------------------------------------------------------------- resources
    def characters_json(self) -> str:
        return _dumps([c.model_dump() for c in self._lore().load_bible().characters])

    def locations_json(self) -> str:
        return _dumps([c.model_dump() for c in self._lore().load_bible().locations])

    def phases_json(self) -> str:
        return _dumps([c.model_dump() for c in self._lore().load_bible().phases])

    def lore_json(self) -> str:
        return _dumps(self._lore().load_state().model_dump())

    def config_json(self) -> str:
        return _dumps(load_config(self.root).model_dump(mode="json"))

    def satire_prompt(self, topic: str, characters: str) -> str:
        cfg, lm = load_config(self.root), self._lore()
        brief = build_director_brief(
            lm.load_bible(),
            lm.load_state(),
            cfg.duration,
            topic=topic or None,
            characters=characters.split(",") if characters else None,
            root=self.root,
        )
        return render_brief_prompt(brief)


def _dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)
