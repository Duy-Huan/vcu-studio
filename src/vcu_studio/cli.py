"""`vcu` command line interface (Typer)."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import typer
import yaml

from vcu_studio import config as cfg_mod
from vcu_studio import mcp_server
from vcu_studio.config import ConfigError, load_config, project_root, reset_config, save_config, set_config_value
from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.core.docs_check import DOC_NAMES, check_docs
from vcu_studio.core.doctor import run_doctor
from vcu_studio.core.duration_policy import DurationError
from vcu_studio.core.html_parser import ParseError
from vcu_studio.core.lore_manager import LoreError, LoreManager
from vcu_studio.core.runner import CommandError, Runner, SubprocessRunner
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.core.vram_guard import VramError
from vcu_studio.engines import (
    asset_qc,
    clip_qc,
    farm_setup,
    image_gen,
    news_scraper,
    render_farm,
    season_poster,
    video_editor,
    wardrobe,
)
from vcu_studio.engines.colab_client import ColabError, ColabVideoClient
from vcu_studio.engines.image_gen import ImageGenError, build_requests, generate_assets, write_prompt_pack
from vcu_studio.engines.lipsync_engine import LipsyncError
from vcu_studio.engines.pipeline import Pipeline, PipelineError, RenderResult, comfy_client, prepare_render
from vcu_studio.engines.script_builder import (
    BriefError,
    build_director_brief,
    render_brief_prompt,
    script_to_commit,
    validate_and_save_script,
)
from vcu_studio.engines.season_poster import PosterError
from vcu_studio.engines.storyboard import StoryboardError
from vcu_studio.engines.talk_video import TalkVideoError
from vcu_studio.engines.tiktok_uploader import auth_check
from vcu_studio.engines.tts_engine import TtsError
from vcu_studio.engines.video_editor import EditorError
from vcu_studio.factory.service import FactoryService, ServiceError
from vcu_studio.mcp_server import run_server
from vcu_studio.service import StudioService
from vcu_studio.web.app import serve_web

app = typer.Typer(help="VCU Studio - Anh em Vườn Cừa video factory", no_args_is_help=True)
config_app = typer.Typer(help="Show or change config.yaml", no_args_is_help=True)
lore_app = typer.Typer(help="Inspect the universe state", no_args_is_help=True)
assets_app = typer.Typer(help="Reference images (characters + locations)", no_args_is_help=True)
app.add_typer(config_app, name="config")
app.add_typer(lore_app, name="lore")
news_app = typer.Typer(help="Hot Vietnamese news", no_args_is_help=True)
script_app = typer.Typer(help="Director brief + script validation (> 1 minute rule)", no_args_is_help=True)
factory_app = typer.Typer(
    help="Film factory: autopilot on the local GPU + a Colab GPU, quality gate, status", no_args_is_help=True
)
app.add_typer(assets_app, name="assets")
app.add_typer(factory_app, name="factory")
app.add_typer(news_app, name="news")
tiktok_app = typer.Typer(help="TikTok publisher (private by default, > 1 minute only)", no_args_is_help=True)
app.add_typer(script_app, name="script")
app.add_typer(tiktok_app, name="tiktok")
docs_app = typer.Typer(help="Architecture + user guide (.md and .html)", no_args_is_help=True)
app.add_typer(docs_app, name="docs")
craft_app = typer.Typer(
    help="Director craft: satire analysis, story plan, voices, review, shot actions", no_args_is_help=True
)
app.add_typer(craft_app, name="craft")
wardrobe_app = typer.Typer(
    help="Zero-token wardrobe overlay library & context-aware event outfits (active from ep 3+)",
    no_args_is_help=True,
)
app.add_typer(wardrobe_app, name="wardrobe")


def say(msg: str) -> None:
    typer.echo(msg)


def fail(msg: str) -> typer.Exit:
    typer.echo(f"ERROR: {msg}")
    return typer.Exit(1)


def _emit(result: dict[str, Any]) -> None:
    """Print a StudioService result as JSON; exit 1 when it is not ok."""
    say(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["ok"]:
        raise typer.Exit(1)


@craft_app.command("analyze")
def craft_analyze(title: str = typer.Option(...), url: str = typer.Option(...), summary: str = "") -> None:
    """Satire angles of an official news article."""
    _emit(StudioService(project_root()).satire_analysis(title, url, summary))


@craft_app.command("plan")
def craft_plan(
    title: str = typer.Option(...),
    url: str = typer.Option(...),
    summary: str = "",
    angle: int = 0,
    chars: str | None = None,
    scene: str | None = None,
) -> None:
    """Story plan (logline, 4-act beats) + dialogue guide + brief; saves output/ep_XXX/story_plan.json."""
    _emit(StudioService(project_root()).story_plan(title, url, summary, angle, chars, scene))


@craft_app.command("voices")
def craft_voices(chars: str = typer.Option(..., help="comma-separated character ids")) -> None:
    """Dialogue guide (voice, catchphrases, Quảng Nam words) for the cast."""
    _emit(StudioService(project_root()).dialogue_guide(chars))


@craft_app.command("review")
def craft_review(script: Path = typer.Option(..., exists=True)) -> None:
    """Score the satire craft of a script (exit 1 below the bar)."""
    _emit(StudioService(project_root()).review_script(script.read_text(encoding="utf-8")))


@craft_app.command("actions")
def craft_actions(script: Path = typer.Option(..., exists=True)) -> None:
    """Body action + camera for every line (image-to-video plan)."""
    _emit(StudioService(project_root()).shot_actions(script.read_text(encoding="utf-8")))


@docs_app.command("list")
def docs_list() -> None:
    """Print the doc files (open the .html in a browser, or /docs on the WebGUI)."""
    root = project_root()
    for name in DOC_NAMES:
        for ext in ("md", "html"):
            path = root / "docs" / f"{name}.{ext}"
            say(f"docs/{name}.{ext}  {'ok' if path.exists() else 'missing'}")


@docs_app.command("check")
def docs_check() -> None:
    """Verify the 4 doc files exist, are valid HTML, have no broken links and keep .md/.html sections in sync."""
    problems = check_docs(project_root())
    for line in problems:
        say(f"ERROR {line}")
    if problems:
        raise typer.Exit(1)
    say("docs OK")


@app.command()
def init(
    from_html: Path = typer.Option(..., "--from-html", help="proposal HTML with the world bible"),
    force: bool = typer.Option(False, "--force", help="overwrite existing lore files"),
) -> None:
    """Parse the proposal into data/world_bible.json + data/universe_state.json."""
    root = project_root()
    try:
        cfg = load_config(root)
        bible, _ = LoreManager(root, cfg.duration).init_from_html(from_html, cfg, force=force)
    except (LoreError, ParseError, ConfigError) as exc:
        raise fail(str(exc)) from exc
    if not (root / "config.yaml").exists():
        save_config(root, cfg)
    say(
        f"Initialised {bible.village_name}: {len(bible.characters)} characters, "
        f"{len(bible.locations)} locations, {len(bible.phases)} phases."
    )


@app.command()
def doctor() -> None:
    """Check the environment."""
    checks = run_doctor(project_root())
    for c in checks:
        say(f"[{c.level.upper()}] {c.name}: {c.detail}")
    if any(c.level == "fail" for c in checks):
        raise typer.Exit(1)


@config_app.command("show")
def config_show() -> None:
    say(yaml.safe_dump(load_config(project_root()).model_dump(), allow_unicode=True, sort_keys=False))


@config_app.command("set")
def config_set(key: str, value: str) -> None:
    root = project_root()
    try:
        save_config(root, set_config_value(load_config(root), key, value))
    except ConfigError as exc:
        raise fail(str(exc)) from exc
    say(f"{key} = {value}")


@config_app.command("reset")
def config_reset() -> None:
    reset_config(project_root())
    say("config reset to defaults")


@lore_app.command("show")
def lore_show() -> None:
    try:
        lm = LoreManager(project_root())
        bible, state = lm.load_bible(), lm.load_state()
    except LoreError as exc:
        raise fail(str(exc)) from exc
    say(f"Universe: {state.universe_name}")
    say(
        f"Episodes: {state.episode_count} | Phase: {state.current_phase} | Open setups: "
        f"{sum(1 for s in state.open_setups if s.resolved_ep is None)}"
    )
    for c in bible.characters:
        cs = state.characters[c.id]
        debt = f" debt={cs.debt_to_ba_tam}" if cs.debt_to_ba_tam is not None else ""
        say(f"- {c.name} ({c.id}) [{c.faction_label}]{debt} - {cs.status}")


@lore_app.command("reset-state")
def lore_reset() -> None:
    try:
        LoreManager(project_root()).reset_state()
    except LoreError as exc:
        raise fail(str(exc)) from exc
    say("universe state reset to episode 0")


def _season(root: Path, season: str | None) -> str:
    return image_gen.resolve_season(season or load_config(root).season, datetime.now().month)


@assets_app.command("prompts")
def assets_prompts(season: str | None = typer.Option(None, help="auto | spring_bloom | summer | winter")) -> None:
    """Write data/asset_prompts.json (image prompt pack)."""
    root = project_root()
    try:
        bible = LoreManager(root).load_bible()
        resolved = _season(root, season)
    except (LoreError, ConfigError, ImageGenError) as exc:
        raise fail(str(exc)) from exc
    write_prompt_pack(bible, root / "data" / "asset_prompts.json", season=resolved)
    say(f"prompt pack written ({resolved}): {len(build_requests(bible, season=resolved))} requests")


@assets_app.command("generate")
def assets_generate(
    backend: str | None = typer.Option(None, help="placeholder | comfyui (default: config.image_backend)"),
    only: str | None = typer.Option(
        None,
        help="masters | model (derived from the locked master) | scenes | angles (camera set-ups of each scene) | "
        "keyframes (character in a location)",
    ),
    ids: list[str] | None = typer.Option(None, "--id", help="limit to character/location ids"),
    locations: list[str] | None = typer.Option(None, "--location", help="keyframes: limit to location ids"),
    season: str | None = typer.Option(None, help="auto | spring_bloom | summer | winter (default: config.season)"),
    overwrite: bool = typer.Option(False, "--overwrite"),
) -> None:
    root = project_root()
    try:
        cfg = load_config(root)
        bible = LoreManager(root).load_bible()
        resolved = _season(root, season)
        requests = build_requests(bible, only=only, ids=ids, locations=locations, season=resolved)
        engine = image_gen.make_backend(backend or cfg.image_backend, root, cfg)
        results = generate_assets(requests, engine, root, overwrite=overwrite)
    except (LoreError, ConfigError, ImageGenError) as exc:
        raise fail(str(exc)) from exc
    made = sum(1 for r in results if r.generated)
    blocked = [r for r in results if r.blocked]
    skipped = len(results) - made - len(blocked)
    say(
        f"{len(results)} assets via {engine.name} ({resolved}): generated {made}, skipped {skipped}, "
        f"blocked {len(blocked)}"
    )
    for r in results:
        if r.warning:
            say(f"QC warning {r.request.id}/{r.request.shot}: {r.warning}")
    waiting_scenes = sorted({r.request.id for r in blocked if r.request.kind == "angle"})
    if waiting_scenes:
        say(f"angles wait for their scene master (run --only scenes first): {' '.join(waiting_scenes)}")
    names = " ".join(sorted({r.request.id for r in blocked if r.request.kind != "angle"}))
    if names:
        say("blocked until the master is approved: review assets/characters/<id>/model/master.png, then")
        say(f"  vcu assets lock {names}")


@assets_app.command("lock")
def assets_lock(character_id: str) -> None:
    """Approve a character's master image: never regenerated again, everything else derives from it."""
    r = StudioService(project_root()).lock_character(character_id)
    if not r["ok"]:
        raise fail(r["error"])
    say(f"locked {character_id}: {r['lock']['master']} sha256 {r['lock']['sha256'][:12]}")


@assets_app.command("unlock")
def assets_unlock(character_id: str) -> None:
    """Unlock a character to redesign its master (derived images must then be regenerated)."""
    if not StudioService(project_root()).unlock_character(character_id)["unlocked"]:
        raise fail(f"{character_id} was not locked")
    say(f"unlocked {character_id}")


@assets_app.command("locks")
def assets_locks() -> None:
    locks = StudioService(project_root()).character_locks()["locks"]
    if not locks:
        say("no locked characters yet")
    for cid, lock in locks.items():
        say(f"{cid}: {lock['master']} sha256 {lock['sha256'][:12]} locked {lock['locked_at']}")


@assets_app.command("coverage")
def assets_coverage() -> None:
    """Every character pack and every location angle set: what exists, what is missing, what is blank."""
    root = project_root()
    try:
        bible = LoreManager(root).load_bible()
    except LoreError as exc:
        raise fail(str(exc)) from exc
    report = asset_qc.coverage_report(root, bible)
    say(f"characters: {report.character_images}/{report.character_expected} images")
    say(f"locations: {report.scene_images}/{report.scene_expected} images")
    for path in report.missing:
        say(f"MISSING {path}")
    for path in report.blank:
        say(f"BLANK {path}")
    if not report.complete:
        raise typer.Exit(1)


@assets_app.command("check")
def assets_check() -> None:
    root = project_root()
    try:
        bible = LoreManager(root).load_bible()
    except LoreError as exc:
        raise fail(str(exc)) from exc
    missing = 0
    for c in bible.characters:
        ok = (root / c.image).exists()
        missing += not ok
        say(f"{'OK' if ok else 'MISSING'} character image: {c.id}")
        if not (root / c.voice.ref_wav).exists():
            say(f"WARN voice sample missing (needed for f5_tts): {c.voice.ref_wav}")
    for loc in bible.locations:
        ok = (root / loc.scene_image).exists()
        missing += not ok
        say(f"{'OK' if ok else 'MISSING'} scene image: {loc.id}")
    if missing:
        raise typer.Exit(1)


@news_app.command("fetch")
def news_fetch(limit: int = typer.Option(10, help="max items")) -> None:
    result = news_scraper.fetch_news(news_scraper.default_fetcher(), limit=limit)
    for i, item in enumerate(result.items, start=1):
        say(f"{i}. [{item.score:.0f}] {item.title} ({item.source})")
    for err in result.errors:
        say(f"WARN feed failed - {err}")


@script_app.command("brief")
def script_brief(
    topic: str | None = typer.Option(None, help="manual topic, e.g. 'giá vàng'"),
    chars: str | None = typer.Option(None, help="comma separated character ids"),
    scene: str | None = typer.Option(None, help="location id"),
    news: bool = typer.Option(False, "--news", help="fetch hot news first"),
    prompt: bool = typer.Option(False, "--prompt", help="print the showrunner prompt instead of JSON"),
) -> None:
    """Build the DirectorBrief for the next episode and save it to output/ep_XXX/brief.json."""
    root = project_root()
    try:
        cfg = load_config(root)
        lm = LoreManager(root, cfg.duration)
        items = news_scraper.fetch_news(news_scraper.default_fetcher()).items if news else None
        brief = build_director_brief(
            lm.load_bible(),
            lm.load_state(),
            cfg.duration,
            topic=topic,
            news=items,
            characters=chars.split(",") if chars else None,
            scene_id=scene,
            root=root,
        )
    except (LoreError, ConfigError, BriefError) as exc:
        raise fail(str(exc)) from exc
    out = root / "output" / f"ep_{brief.episode:03d}" / "brief.json"
    atomic_write_text(out, brief.model_dump_json(indent=2) + "\n")
    say(render_brief_prompt(brief) if prompt else brief.model_dump_json(indent=2))


@script_app.command("validate")
def script_validate(file: Path) -> None:
    """Validate a script (61-90s rule included) and save it to output/ep_XXX/script.json."""
    root = project_root()
    try:
        cfg = load_config(root)
        lm = LoreManager(root, cfg.duration)
        text = file.read_text(encoding="utf-8")
        result = validate_and_save_script(text, lm.load_bible(), lm.load_state(), cfg.duration, root)
    except (LoreError, ConfigError, OSError) as exc:
        raise fail(str(exc)) from exc
    say(f"estimated {result.estimated_seconds:.1f}s, {result.word_count} words")
    for issue in result.errors:
        say(f"ERROR {issue.code}: {issue.message}")
    if not result.ok:
        raise typer.Exit(1)
    say(f"OK saved {result.path}")


RENDER_ERRORS = (
    farm_setup.FarmError,
    LoreError,
    ConfigError,
    PipelineError,
    DurationError,
    TtsError,
    LipsyncError,
    EditorError,
    CommandError,
    VramError,
    StoryboardError,
    TalkVideoError,
    ColabError,
    OSError,
    ValueError,
)


def make_runner() -> Runner:
    return SubprocessRunner()


def _prepare(script_file: Path, dry_run: bool, out_dir: Path | None) -> tuple[Pipeline, EpisodeScript, Path, int]:
    return prepare_render(project_root(), make_runner(), script_file, dry_run, out_dir)


def _say_result(result: RenderResult) -> None:
    say(f"OK {result.video} - {result.duration_sec:.1f}s via {result.encoder} (extended {result.extended_sec:.1f}s)")


@app.command()
def render(
    script: Path = typer.Option(..., "--script", help="validated script JSON"),
    dry_run: bool = typer.Option(False, "--dry-run", help="CPU only: tone audio, ultrafast x264, no GPU models"),
    out_dir: Path | None = typer.Option(None, "--out-dir", help="default: output/ep_XXX"),
) -> None:
    """Render a full episode (always > 1 minute; the final ffprobe gate enforces it)."""
    try:
        pipeline, parsed, target, episode = _prepare(script, dry_run, out_dir)
        _say_result(pipeline.render(parsed, target, episode))
    except RENDER_ERRORS as exc:
        raise fail(str(exc)) from exc


@app.command()
def storyboard(
    script: Path = typer.Option(..., "--script", help="validated script JSON with a shot on every line"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    out_dir: Path | None = typer.Option(None, "--out-dir"),
    colab_gpu: str | None = typer.Option(
        None, "--colab-gpu", help="draw the pictures on a Colab GPU: T4 | L4 | G4 | A100 | H100"
    ),
) -> None:
    """Compose the opening picture of every shot for the director to review (no video yet)."""
    client: ColabVideoClient | None = None
    try:
        pipeline, parsed, target, _ = _prepare(script, dry_run, out_dir)
        if colab_gpu:  # same Qwen-Image-Edit graphs, on a rented GPU; voices and the sheet stay on this machine
            client = ColabVideoClient(make_runner(), session=f"vcu-sb-{uuid.uuid4().hex[:6]}", gpu=colab_gpu)
            pipeline = farm_setup.colab_pipeline(project_root(), make_runner(), client)
        board = pipeline.stage_storyboard(parsed, target)
    except RENDER_ERRORS as exc:
        raise fail(str(exc)) from exc
    finally:
        if client:
            client.close()
    say(f"storyboard: {len(board.frames)} segments, {len(set(board.frames))} pictures -> {board.sheet}")


@app.command()
def poster(
    season: str = typer.Option(..., "--season", help="season_NN: reads data/posters/season_NN.json"),
    copy_to: Path | None = typer.Option(None, "--copy-to", help="also copy the pictures here (the Drive folder)"),
) -> None:
    """Make the 3-4 intro posters of a season (GTA loading-screen style) into output/posters/<season>/."""
    root = project_root()
    try:
        bible = LoreManager(root, load_config(root).duration).load_bible()
        client = comfy_client(load_config(root).comfyui_url)
        try:
            made = season_poster.generate(root, season, season_poster.load_specs(root, season), bible, client, copy_to)
        finally:
            client.free()
    except (PosterError, StoryboardError, TalkVideoError) as exc:
        raise fail(str(exc)) from exc
    for file in made:
        say(f"poster: {file}")


@app.command()
def qc(out_dir: Path = typer.Option(..., "--out-dir", help="episode output folder; works during a render too")) -> None:
    """Check rendered clips without spending tokens; prints only what is worth opening."""
    try:
        report = clip_qc.check_episode(out_dir, SubprocessRunner())
    except (clip_qc.ClipQcError, CommandError) as exc:
        raise fail(str(exc)) from exc
    for line in report.flagged():
        say(line)
    say(f"qc: {len(report.clips)} clips checked, {len(report.flagged())} flagged -> {out_dir / 'qc'}")
    if not report.ok:
        raise typer.Exit(1)


@app.command()
def farm(
    episodes: list[Path] = typer.Argument(..., help="episode folders (output/ep_NNN), each with script.json"),
    mode: str = typer.Option("gpu", "--mode", help="gpu (this machine) | colab | parallel (both)"),
    colab_workers: int = typer.Option(1, "--colab-workers", help="Colab sessions running side by side"),
    colab_gpu: str = typer.Option("T4", "--colab-gpu", help="T4 | L4 | G4 | A100 | H100"),
    force: bool = typer.Option(False, "--force", help="render finished episodes again"),
    require_storyboard: bool = typer.Option(True, "--require-storyboard/--no-require-storyboard"),
    plan: bool = typer.Option(False, "--plan", help="check the episodes and show the workers, render nothing"),
) -> None:
    """Render several episodes; each goes to whichever GPU is free. All output stays in the local episode folders."""
    root = project_root()
    try:
        if mode not in ("gpu", "colab", "parallel"):
            raise farm_setup.FarmError("--mode must be gpu, colab or parallel")
        planned = farm_setup.load_episodes(root, episodes, require_storyboard)
        workers = farm_setup.build_workers(
            root, planned, make_runner(), cast(farm_setup.Mode, mode),
            colab_workers=colab_workers, colab_gpu=colab_gpu, force=force,
        )  # fmt: skip
    except RENDER_ERRORS as exc:
        raise fail(str(exc)) from exc
    names = ", ".join(w.name for w in workers)
    say(f"farm: {', '.join(f'ep {p.job.episode:03d}' for p in planned)} on {names}")
    if plan:
        say("plan only: nothing rendered")
        return
    report_path = root / "output" / "farm_report.json"
    report = render_farm.run_farm([p.job for p in planned], workers, report_path, say=say)
    for state in report.episodes:
        for note in state.result.notes if state.result else []:
            say(f"ep {state.episode:03d} check: {note}")
        if state.status != "done":
            say(f"ep {state.episode:03d} {state.status}: {state.error or 'no worker left'}")
    done = sum(e.status == "done" for e in report.episodes)
    say(f"farm: {done}/{len(report.episodes)} episodes done -> {report_path}")
    if not report.ok:
        raise typer.Exit(1)


@app.command()
def stage(
    name: str = typer.Argument(..., help="tts | lipsync | edit"),
    script: Path = typer.Option(..., "--script"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    out_dir: Path | None = typer.Option(None, "--out-dir"),
) -> None:
    """Run a single stage of the pipeline."""
    if name not in ("tts", "lipsync", "edit"):
        raise fail("stage must be tts, lipsync or edit")
    try:
        pipeline, parsed, target, episode = _prepare(script, dry_run, out_dir)
        if name == "tts":
            say(f"tts done: {pipeline.stage_tts(parsed, target).total_sec:.1f}s of dialogue")
        elif name == "lipsync":
            say(f"lipsync done: {len(pipeline.stage_lipsync(parsed, target))} clips")
        else:
            _say_result(pipeline.stage_edit(parsed, target, episode))
    except RENDER_ERRORS as exc:
        raise fail(str(exc)) from exc


@lore_app.command("commit")
def lore_commit(script: Path = typer.Option(..., "--script"), video: Path = typer.Option(..., "--video")) -> None:
    """Make a rendered episode canon (refuses videos <= 60s)."""
    root = project_root()
    try:
        cfg = load_config(root)
        lm = LoreManager(root, cfg.duration)
        parsed = EpisodeScript.model_validate_json(script.read_text(encoding="utf-8"))
        seconds = video_editor.probe_duration(make_runner(), video)
        state = lm.commit_episode(script_to_commit(parsed, seconds))
    except RENDER_ERRORS as exc:
        raise fail(str(exc)) from exc
    say(f"episode {state.episode_count} committed ({seconds:.1f}s), phase {state.current_phase}")


@app.command("web")
def web_cmd(
    host: str = typer.Option("127.0.0.1"),
    port: int | None = typer.Option(None, help="default: config.web_port (8765)"),
) -> None:
    """Run the WebGUI dashboard (FastAPI + HTMX)."""
    root = project_root()
    serve_web(root, host, port or load_config(root).web_port)


@app.command("mcp")
def mcp_command() -> None:
    """Run the MCP server over stdio (the studio's agent CLIs start it inside the container)."""
    run_server(project_root())


@app.command("mcp-doctor")
def mcp_doctor() -> None:
    """Verify the MCP server registry."""
    server = mcp_server.create_server(StudioService(project_root()))
    counts = asyncio.run(mcp_server.inspect_server(server))
    good = counts == mcp_server.EXPECTED
    say(f"[{'OK' if good else 'FAIL'}] registry: {counts[0]} tools, {counts[1]} resources, {counts[2]} prompt")
    if not good:
        raise typer.Exit(1)


@tiktok_app.command("auth-check")
def tiktok_auth_check() -> None:
    status = auth_check(project_root() / "data" / "tiktok_cookies.txt", datetime.now(UTC))
    say(f"[{'OK' if status.ok else 'FAIL'}] {status.reason}")
    if not status.ok:
        raise typer.Exit(1)


@tiktok_app.command("upload")
def tiktok_upload(
    video: Path = typer.Option(..., "--video"),
    caption: str = typer.Option(..., "--caption"),
    hashtags: str = typer.Option("", "--hashtags"),
    schedule: str | None = typer.Option(
        None, "--schedule", help="ISO time with offset, e.g. 2026-11-29T20:00:00+07:00"
    ),
    public: bool = typer.Option(False, "--public", help="explicitly allow public visibility"),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    service = StudioService(project_root(), runner=make_runner())
    result = service.upload(str(video), caption, hashtags, "public" if public else None, schedule, public, dry_run)
    say(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["ok"]:
        raise typer.Exit(1)


@wardrobe_app.command("init")
def wardrobe_init(
    overwrite: bool = typer.Option(False, "--overwrite", help="regenerate existing PNG overlays"),
) -> None:
    """Create the shared wardrobe overlays + 4 bespoke outfits per character in world_bible.json."""
    root = project_root()
    created = wardrobe.init_wardrobe_library(root, overwrite=overwrite)
    bible_path = root / "data" / "world_bible.json"
    char_created: list[Path] = []
    if bible_path.exists():
        cfg = load_config(root)
        bible = LoreManager(root, cfg.duration).load_bible()
        char_created = wardrobe.init_character_wardrobes(root, bible, overwrite=overwrite)
    say(
        f"OK wardrobe ready ({len(created)} shared + {len(char_created)} character outfits generated, "
        f"{len(wardrobe.load_manifest(root).overlays)} total overlays)"
    )


@wardrobe_app.command("import")
def wardrobe_import(
    overlay_id: str = typer.Argument(..., help="overlay identifier, e.g. rain_poncho or custom_hat"),
    image: Path = typer.Argument(..., help="source PNG image (e.g. from an open-source CC0 asset pack)"),
    anchor: str = typer.Option("torso", "--anchor", help="head | neck | chest | torso"),
    source: str = typer.Option("local", "--source", help="origin URL or pack name"),
    license_name: str = typer.Option("CC0-1.0", "--license", help="asset license"),
) -> None:
    """Import an external/open-source PNG into assets/wardrobe/overlays/."""
    try:
        entry = wardrobe.import_overlay(
            project_root(),
            overlay_id,
            image,
            anchor=anchor,
            source=source,
            license_name=license_name,
        )
    except wardrobe.WardrobeError as exc:
        raise fail(str(exc)) from exc
    say(f"OK imported {entry.id} -> {entry.path} (anchor={entry.anchor}, license={entry.license})")


@wardrobe_app.command("plan")
def wardrobe_plan(
    script: Path = typer.Option(..., "--script", exists=True, help="episode script JSON"),
    episode: int = typer.Option(..., "--episode", help="episode number (active from episode 3+)"),
) -> None:
    """Preview the zero-token context-aware wardrobe overlay plan for an episode."""
    root = project_root()
    parsed = EpisodeScript.model_validate_json(script.read_text(encoding="utf-8"))
    plan = wardrobe.resolve_wardrobe_plan(parsed, episode, wardrobe.load_manifest(root))
    say(plan.model_dump_json(indent=2))


def main() -> None:
    app()


_ = cfg_mod  # keep module import for monkeypatching in tests

if __name__ == "__main__":
    main()


@factory_app.command("run")
def factory_run(
    last: int | None = typer.Option(None, help="produce up to this episode (default: factory.last_episode)"),
    local: bool | None = typer.Option(None, help="use the local GPU"),
    colab: bool | None = typer.Option(None, help="use a Colab GPU session in parallel"),
    colab_gpu: str | None = typer.Option(None, help="T4 | L4 | A100 ..."),
    drive: str | None = typer.Option(None, help="copy finished episodes to <drive>/season_NN/episode_NNN.mp4"),
) -> None:
    """Run the factory until stopped (Ctrl+C): storyboard, render, QC, deliver and commit every episode in order."""
    from vcu_studio.factory.engine import Factory, PopenLauncher
    from vcu_studio.factory.shots import build_script
    from vcu_studio.factory.stories import StoryCatalog

    root = project_root()
    config = load_config(root)
    wanted = {"last_episode": last, "local": local, "colab": colab, "colab_gpu": colab_gpu, "drive_dir": drive}
    cfg = config.factory.model_copy(update={k: v for k, v in wanted.items() if v is not None})
    runner = make_runner()
    catalog = StoryCatalog(runner, repo=root)
    from vcu_studio.factory import preflight
    from vcu_studio.factory.alerts import Alerts

    factory = Factory(
        root,
        cfg,
        PopenLauncher(),
        runner,
        config.duration,
        prepare=lambda n: build_script(root, n, catalog),
        check=lambda first, count: preflight.run(root, catalog, config, first, count),
        alerts=Alerts(root, cfg.alert_webhook),
    )
    typer.echo(
        f"factory: episodes up to {cfg.last_episode}, local={cfg.local}, colab={cfg.colab} ({cfg.colab_gpu}); Ctrl+C stops"
    )
    factory.run()


@factory_app.command("status")
def factory_status(rows: int = typer.Option(14, help="queue rows to show")) -> None:
    """Progress of the factory: running or not, lanes, seasons, queue, held episodes and the last events."""
    from vcu_studio.factory import control

    root = project_root()
    snap = control.snapshot(root, load_config(root).factory)
    state = "running" if snap["factory_running"] else "NOT running"
    typer.echo(
        f"factory {state}{' (paused)' if snap['paused'] else ''} - committed {snap['committed']}/{snap['last_episode']}"
    )
    for lane, job in snap["lanes"].items():
        typer.echo(f"  {lane}: {job['kind'] + ' ep' + str(job['episode']) if job else 'idle'}")
    units = snap["colab_units"]
    if units:
        typer.echo(
            f"  colab: {'up' if snap['colab_up'] else 'down'}, {units.get('balance')} units, {units.get('rate')}/h"
        )
    typer.echo(
        "  seasons: "
        + " ".join(f"S{s['season']}:{s['committed']}/{s['total']}" for s in snap["seasons"] if s["committed"])
    )
    for q in snap["queue"][:rows]:
        extra = f" HOLD: {'; '.join(q['hold'])}" if q["hold"] else ""
        typer.echo(f"  ep{q['number']:03d} {q['stage']:<9} clips={q['clips']:<3}{extra} {q['title']}")
    for line in snap["events"][-6:]:
        typer.echo(f"  | {line}")


def _factory_service() -> FactoryService:
    from vcu_studio.factory.stories import StoryCatalog

    root, runner = project_root(), make_runner()
    return FactoryService(root, StoryCatalog(runner, repo=root), runner)


def _refused(action: Callable[[], Any]) -> Any:
    try:
        return action()
    except ServiceError as exc:
        typer.echo(f"ERROR: {exc}")
        raise typer.Exit(1) from exc


@factory_app.command("preflight")
def factory_preflight_cmd(
    start: int | None = typer.Option(None, "--from", help="first episode (default: the first not committed)"),
    count: int = typer.Option(40, help="how many episodes to check"),
) -> None:
    """Check the stories of the next episodes as production would (no GPU): lists every episode with an error or a warning."""
    from vcu_studio.factory import preflight
    from vcu_studio.factory.stories import StoryCatalog

    root = project_root()
    result = preflight.run(root, StoryCatalog(make_runner(), repo=root), load_config(root), start, count)
    typer.echo(
        f"checked episodes {result['from']}-{result['to']}: {len(result['errors'])} with errors, {len(result['warnings'])} with warnings"
    )
    for number in sorted(result["errors"], key=int):
        typer.echo(
            f"  ep{int(number):03d} "
            + "; ".join(f"{e['code']} ({e['message'][:40]})" for e in result["errors"][number])
        )


@factory_app.command("pause")
def factory_pause() -> None:
    """Stop starting new jobs (running ones finish)."""
    _factory_service().pause("cli", True)
    typer.echo("paused")


@factory_app.command("resume")
def factory_resume() -> None:
    _factory_service().pause("cli", False)
    typer.echo("resumed")


@factory_app.command("approve")
def factory_approve(episode: int) -> None:
    """Allow an episode's storyboard to be rendered (needed only with factory.review_boards: true)."""
    _factory_service().approve("cli", episode)
    typer.echo(f"ep{episode:03d} approved")


@factory_app.command("release")
def factory_release(episode: int) -> None:
    """Let a held episode go on: the factory retries it."""
    released = _factory_service().release("cli", episode)
    typer.echo(f"ep{episode:03d} released" if released else f"ep{episode:03d} was not held")


@factory_app.command("hold")
def factory_hold(episode: int, reason: str = typer.Argument("held by hand")) -> None:
    """Keep an episode from being delivered until `release`."""
    _factory_service().hold("cli", episode, reason)
    typer.echo(f"ep{episode:03d} held")


@factory_app.command("produce")
def factory_produce(
    episodes: str | None = typer.Option(None, help="comma separated episode numbers, e.g. 13,14,15"),
    season: int | None = typer.Option(None, help="a whole season"),
    until: int | None = typer.Option(None, help="everything not yet committed up to this episode"),
    device: str = typer.Option("auto", help="auto | gpu | colab"),
) -> None:
    """Order episodes to be made first (at most 12 per call); the running factory picks the order up."""
    numbers = [int(x) for x in episodes.split(",") if x.strip()] if episodes else None
    order = _refused(lambda: _factory_service().produce("cli", numbers, season, until, device))
    typer.echo(f"order #{order['id']}: episodes {order['episodes']} ({order['device']})")


@factory_app.command("cancel")
def factory_cancel(episode: int) -> None:
    """Take an episode out of the orders."""
    typer.echo("removed from the orders" if _factory_service().cancel("cli", episode) else "was not ordered")


@factory_app.command("retake")
def factory_retake(episode: int, line: int, part: str = typer.Option("line", help="line | beat")) -> None:
    """Draw one shot again (line numbers as in the dashboard); the other shots are kept."""
    done = _refused(lambda: _factory_service().retake("cli", episode, line, part))
    typer.echo(f"ep{episode:03d} line {line} ({part}) is now take {done['take']}")


@factory_app.command("set")
def factory_set(key: str, value: str) -> None:
    """Change a setting while the factory runs (last_episode, local, colab, colab_gpu, review_boards, board_ahead, colab_min_balance)."""
    from vcu_studio.factory.settings import parse_value

    result = _refused(lambda: _factory_service().set_setting("cli", key, parse_value(value)))
    typer.echo(f"{key} = {result[key]}")


@factory_app.command("token")
def factory_token(
    rotate: bool = typer.Option(False, help="issue a new token (connected AIs stop working until given it)"),
) -> None:
    """Show the MCP token and how to connect Claude Code, Antigravity and Codex to http://127.0.0.1:8765/mcp."""
    from vcu_studio.factory import auth

    root = project_root()
    token = auth.ensure_token(root, rotate)
    if rotate:
        _factory_service().audit("cli", "rotate_token")
    typer.echo(f"token file: {auth.token_path(root)} (keep it private)\n")
    for name, text in auth.snippets("http://127.0.0.1:8765/mcp", token).items():
        typer.echo(f"--- {name}\n{text}\n")


@factory_app.command("audit")
def factory_audit(limit: int = typer.Option(20)) -> None:
    """Who did what to the factory lately (dashboard, CLI, AI)."""
    import time as _time

    for row in _factory_service().audit_log(limit):
        typer.echo(
            f"{_time.strftime('%m-%d %H:%M', _time.localtime(row['time']))} {row['by']:<14} {row['action']} {row['args']}"
        )
