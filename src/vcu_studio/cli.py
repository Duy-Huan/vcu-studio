"""`vcu` command line interface (Typer)."""

from __future__ import annotations

import re
from pathlib import Path

import typer
import yaml

from vcu_studio import config as cfg_mod
from vcu_studio.config import ConfigError, load_config, project_root, reset_config, save_config, set_config_value
from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.core.doctor import run_doctor
from vcu_studio.core.duration_policy import DurationError
from vcu_studio.core.html_parser import ParseError
from vcu_studio.core.lore_manager import LoreError, LoreManager
from vcu_studio.core.runner import CommandError, Runner, SubprocessRunner
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.core.vram_guard import VramError
from vcu_studio.engines import image_gen, news_scraper, video_editor
from vcu_studio.engines.image_gen import ImageGenError, build_requests, generate_assets, write_prompt_pack
from vcu_studio.engines.lipsync_engine import LipsyncError
from vcu_studio.engines.pipeline import Pipeline, PipelineError, RenderResult, make_deps
from vcu_studio.engines.script_builder import (
    BriefError,
    build_director_brief,
    render_brief_prompt,
    script_to_commit,
    validate_and_save_script,
    validate_script,
)
from vcu_studio.engines.tts_engine import TtsError
from vcu_studio.engines.video_editor import EditorError

app = typer.Typer(help="VCU Studio - Anh em Vườn Cừa video factory", no_args_is_help=True)
config_app = typer.Typer(help="Show or change config.yaml", no_args_is_help=True)
lore_app = typer.Typer(help="Inspect the universe state", no_args_is_help=True)
assets_app = typer.Typer(help="Reference images (characters + locations)", no_args_is_help=True)
app.add_typer(config_app, name="config")
app.add_typer(lore_app, name="lore")
news_app = typer.Typer(help="Hot Vietnamese news", no_args_is_help=True)
script_app = typer.Typer(help="Director brief + script validation (> 1 minute rule)", no_args_is_help=True)
app.add_typer(assets_app, name="assets")
app.add_typer(news_app, name="news")
app.add_typer(script_app, name="script")


def say(msg: str) -> None:
    typer.echo(msg)


def fail(msg: str) -> typer.Exit:
    typer.echo(f"ERROR: {msg}")
    return typer.Exit(1)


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


@assets_app.command("prompts")
def assets_prompts() -> None:
    """Write data/asset_prompts.json (image prompt pack)."""
    root = project_root()
    try:
        bible = LoreManager(root).load_bible()
    except LoreError as exc:
        raise fail(str(exc)) from exc
    write_prompt_pack(bible, root / "data" / "asset_prompts.json")
    say(f"prompt pack written: {len(build_requests(bible))} requests")


@assets_app.command("generate")
def assets_generate(
    backend: str | None = typer.Option(None, help="placeholder | comfyui (default: config.image_backend)"),
    only: str | None = typer.Option(None, help="chars | scenes"),
    ids: list[str] | None = typer.Option(None, "--id", help="limit to character/location ids"),
    overwrite: bool = typer.Option(False, "--overwrite"),
) -> None:
    root = project_root()
    try:
        cfg = load_config(root)
        bible = LoreManager(root).load_bible()
        requests = build_requests(bible, only=only, ids=ids)
        engine = image_gen.make_backend(backend or cfg.image_backend, root, cfg)
        results = generate_assets(requests, engine, root, overwrite=overwrite)
    except (LoreError, ConfigError, ImageGenError) as exc:
        raise fail(str(exc)) from exc
    made = sum(1 for r in results if r.generated)
    say(f"{len(results)} assets via {engine.name}: generated {made}, skipped {len(results) - made}")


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
    LoreError,
    ConfigError,
    PipelineError,
    DurationError,
    TtsError,
    LipsyncError,
    EditorError,
    CommandError,
    VramError,
    OSError,
    ValueError,
)


def make_runner() -> Runner:
    return SubprocessRunner()


def _prepare(script_file: Path, dry_run: bool, out_dir: Path | None) -> tuple[Pipeline, EpisodeScript, Path, int]:
    root = project_root()
    cfg = load_config(root)
    lm = LoreManager(root, cfg.duration)
    bible, state = lm.load_bible(), lm.load_state()
    script = EpisodeScript.model_validate_json(script_file.read_text(encoding="utf-8"))
    report = validate_script(script, bible, state, cfg.duration)
    if not report.ok:
        raise PipelineError("; ".join(f"{i.code}: {i.message}" for i in report.errors))
    match = re.search(r"ep_(\d+)", out_dir.name) if out_dir else None
    episode = int(match.group(1)) if match else state.episode_count + 1
    target = out_dir or root / "output" / f"ep_{episode:03d}"
    return Pipeline(root, cfg, bible, make_deps(cfg, root, make_runner(), dry_run)), script, target, episode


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


def main() -> None:
    app()


_ = cfg_mod  # keep module import for monkeypatching in tests

if __name__ == "__main__":
    main()
