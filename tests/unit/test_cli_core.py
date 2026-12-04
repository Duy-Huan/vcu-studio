import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from vcu_studio import cli
from vcu_studio.cli import app
from vcu_studio.config import load_config
from vcu_studio.engines import image_gen

runner = CliRunner()


@pytest.fixture
def inited(root: Path, proposal_path: Path) -> Path:
    r = runner.invoke(app, ["init", "--from-html", str(proposal_path)])
    assert r.exit_code == 0, r.output
    return root


def test_init(root: Path, proposal_path: Path) -> None:
    r = runner.invoke(app, ["init", "--from-html", str(proposal_path)])
    assert r.exit_code == 0 and "10 characters, 14 locations" in r.output
    assert (root / "config.yaml").exists()
    r2 = runner.invoke(app, ["init", "--from-html", str(proposal_path)])
    assert r2.exit_code == 1 and "already exist" in r2.output
    assert runner.invoke(app, ["init", "--from-html", str(proposal_path), "--force"]).exit_code == 0


def test_init_missing_file(root: Path) -> None:
    r = runner.invoke(app, ["init", "--from-html", str(root / "no.html")])
    assert r.exit_code == 1 and "not found" in r.output


def test_init_keeps_existing_config(root: Path, proposal_path: Path) -> None:
    (root / "config.yaml").write_text("web_port: 9999\n")
    runner.invoke(app, ["init", "--from-html", str(proposal_path)])
    assert load_config(root).web_port == 9999


def test_config_cmds(root: Path) -> None:
    r = runner.invoke(app, ["config", "show"])
    assert r.exit_code == 0 and "61.0" in r.output
    assert runner.invoke(app, ["config", "set", "tts_engine", "f5_tts"]).exit_code == 0
    assert load_config(root).tts_engine == "f5_tts"
    bad = runner.invoke(app, ["config", "set", "duration.min_sec", "60"])
    assert bad.exit_code == 1 and load_config(root).duration.min_sec == 61.0
    assert runner.invoke(app, ["config", "reset"]).exit_code == 0
    assert load_config(root).tts_engine == "edge_tts"


def test_lore_cmds(inited: Path) -> None:
    r = runner.invoke(app, ["lore", "show"])
    assert r.exit_code == 0 and "Cậu Vàng" in r.output and "Episodes: 0" in r.output
    assert runner.invoke(app, ["lore", "reset-state"]).exit_code == 0


def test_lore_without_init(root: Path) -> None:
    assert runner.invoke(app, ["lore", "show"]).exit_code == 1
    assert runner.invoke(app, ["lore", "reset-state"]).exit_code == 1
    assert runner.invoke(app, ["assets", "prompts"]).exit_code == 1
    assert runner.invoke(app, ["assets", "check"]).exit_code == 1
    assert runner.invoke(app, ["assets", "generate"]).exit_code == 1


def test_doctor(inited: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda name: None)
    r = runner.invoke(app, ["doctor"])
    assert r.exit_code == 0 and "WARN" in r.output and "61" in r.output
    monkeypatch.setattr("shutil.which", lambda name: "/bin/" + name)
    assert "OK" in runner.invoke(app, ["doctor"]).output


def test_doctor_fails_without_bible(root: Path) -> None:
    r = runner.invoke(app, ["doctor"])
    assert r.exit_code == 1 and "FAIL" in r.output


def test_assets_prompts_and_check_and_generate(inited: Path) -> None:
    assert runner.invoke(app, ["assets", "prompts"]).exit_code == 0
    assert (inited / "data" / "asset_prompts.json").exists()
    missing = runner.invoke(app, ["assets", "check"])
    assert missing.exit_code == 1 and "MISSING" in missing.output
    gen = runner.invoke(app, ["assets", "generate", "--backend", "placeholder"])
    assert gen.exit_code == 0 and "406" in gen.output and "blocked 270" in gen.output
    assert "vcu assets lock" in gen.output
    assert runner.invoke(app, ["assets", "check"]).exit_code == 1  # heroes wait for locked masters
    for cid in ("cau_vang", "meo_muop", "ba_tam", "bac_truong_thon", "anh_ba_shiper", "den_dat_dai", "cu_ti"):
        assert runner.invoke(app, ["assets", "lock", cid]).exit_code == 0
    for cid in ("thay_giao_hung", "be_na", "chi_dau"):
        assert runner.invoke(app, ["assets", "lock", cid]).exit_code == 0
    gen = runner.invoke(app, ["assets", "generate", "--only", "model", "--backend", "placeholder"])
    assert gen.exit_code == 0 and "generated 270" in gen.output and "blocked 0" in gen.output
    ok = runner.invoke(app, ["assets", "check"])
    assert ok.exit_code == 0 and "warn" in ok.output.lower()
    (inited / "assets" / "voices" / "cau_vang").mkdir(parents=True, exist_ok=True)
    (inited / "assets" / "voices" / "cau_vang" / "normal.wav").write_bytes(b"RIFF")
    assert runner.invoke(app, ["assets", "check"]).exit_code == 0


def test_assets_generate_options(inited: Path) -> None:
    r = runner.invoke(app, ["assets", "generate", "--only", "scenes", "--id", "tap_hoa_ba_tam"])
    assert r.exit_code == 0 and (inited / "assets/scenes/tap_hoa_ba_tam.png").exists()
    r = runner.invoke(app, ["assets", "generate", "--only", "scenes", "--id", "tap_hoa_ba_tam"])
    assert "skipped" in r.output
    r = runner.invoke(app, ["assets", "generate", "--only", "scenes", "--id", "tap_hoa_ba_tam", "--overwrite"])
    assert r.exit_code == 0
    assert runner.invoke(app, ["assets", "generate", "--id", "zzz"]).exit_code == 1
    assert runner.invoke(app, ["assets", "generate", "--backend", "bogus"]).exit_code == 1
    r = runner.invoke(app, ["assets", "generate", "--only", "angles", "--id", "ben_song_tam_ky"])
    assert r.exit_code == 0 and "blocked 8" in r.output and "scene master" in r.output
    assert "vcu assets lock" not in r.output  # scenes are never locked like characters


def test_assets_lock_unlock(inited: Path) -> None:
    assert runner.invoke(app, ["assets", "lock", "cau_vang"]).exit_code == 1  # no master yet
    runner.invoke(app, ["assets", "generate", "--only", "masters", "--id", "cau_vang", "--backend", "placeholder"])
    r = runner.invoke(app, ["assets", "lock", "cau_vang"])
    assert r.exit_code == 0 and "locked cau_vang" in r.output
    r = runner.invoke(app, ["assets", "locks"])
    assert r.exit_code == 0 and "cau_vang" in r.output and "model/master.png" in r.output
    assert runner.invoke(app, ["assets", "unlock", "cau_vang"]).exit_code == 0
    assert runner.invoke(app, ["assets", "unlock", "cau_vang"]).exit_code == 1  # was not locked
    assert "no locked" in runner.invoke(app, ["assets", "locks"]).output


def test_assets_generate_keyframes_and_season(inited: Path) -> None:
    runner.invoke(app, ["assets", "generate", "--only", "masters", "--id", "cau_vang", "--backend", "placeholder"])
    assert runner.invoke(app, ["assets", "lock", "cau_vang"]).exit_code == 0
    args = ["assets", "generate", "--only", "keyframes", "--id", "cau_vang", "--location", "tap_hoa_ba_tam"]
    r = runner.invoke(app, [*args, "--season", "spring_bloom"])
    assert r.exit_code == 0 and "spring_bloom" in r.output
    assert (inited / "assets/keyframes/tap_hoa_ba_tam/cau_vang.png").exists()
    assert runner.invoke(app, [*args, "--season", "monsoon"]).exit_code == 1
    assert runner.invoke(app, ["assets", "generate", "--only", "keyframes", "--location", "moon"]).exit_code == 1
    r = runner.invoke(app, ["assets", "prompts", "--season", "winter"])
    assert r.exit_code == 0 and "winter" in (inited / "data/asset_prompts.json").read_text()
    assert runner.invoke(app, ["assets", "prompts", "--season", "monsoon"]).exit_code == 1


def test_assets_generate_uses_config_backend(inited: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    real = image_gen.make_backend

    def spy(name: str, root: Path, cfg: object):  # type: ignore[no-untyped-def]
        seen.append(name)
        return real("placeholder", root, cfg)  # type: ignore[arg-type]

    monkeypatch.setattr(image_gen, "make_backend", spy)
    runner.invoke(app, ["assets", "generate", "--only", "scenes", "--id", "tap_hoa_ba_tam"])
    assert seen == ["illustrated"]


def test_main_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[int] = []
    monkeypatch.setattr(cli, "app", lambda: called.append(1))
    cli.main()
    assert called == [1]


# ------------------------------------------------------------ phase 2 commands
RSS = (Path(__file__).parents[1] / "fixtures" / "sample_rss.xml").read_text(encoding="utf-8")
SAMPLE = Path(__file__).parents[1] / "fixtures" / "sample_ep01.json"


class _Fetcher:
    def fetch(self, url: str) -> str:
        return RSS


class _FailingFetcher:
    def fetch(self, url: str) -> str:
        from vcu_studio.engines.news_scraper import FeedError

        raise FeedError("offline")


def test_news_fetch(monkeypatch: pytest.MonkeyPatch, root: Path) -> None:
    from vcu_studio.engines import news_scraper

    monkeypatch.setattr(news_scraper, "default_fetcher", lambda: _Fetcher())
    r = runner.invoke(app, ["news", "fetch", "--limit", "2"])
    assert r.exit_code == 0 and "1. [" in r.output and "2. [" in r.output and "3." not in r.output
    monkeypatch.setattr(news_scraper, "default_fetcher", lambda: _FailingFetcher())
    r = runner.invoke(app, ["news", "fetch"])
    assert r.exit_code == 0 and "WARN feed failed" in r.output


def test_script_brief(inited: Path) -> None:
    r = runner.invoke(app, ["script", "brief", "--topic", "giá vàng"])
    assert r.exit_code == 0 and '"episode": 1' in r.output
    assert (inited / "output/ep_001/brief.json").exists()
    r = runner.invoke(app, ["script", "brief", "--chars", "cau_vang,meo_muop", "--scene", "tap_hoa_ba_tam", "--prompt"])
    assert r.exit_code == 0 and "186" in r.output and "tap_hoa_ba_tam" in r.output


def test_script_brief_with_news(inited: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from vcu_studio.engines import news_scraper

    monkeypatch.setattr(news_scraper, "default_fetcher", lambda: _Fetcher())
    r = runner.invoke(app, ["script", "brief", "--news"])
    assert r.exit_code == 0 and "headline" in r.output


def test_script_brief_errors(inited: Path, root: Path) -> None:
    assert runner.invoke(app, ["script", "brief", "--scene", "mars"]).exit_code == 1
    assert runner.invoke(app, ["script", "brief", "--chars", "ghost"]).exit_code == 1


def test_script_brief_without_init(root: Path) -> None:
    assert runner.invoke(app, ["script", "brief"]).exit_code == 1


def test_script_validate_ok_and_too_short(inited: Path, tmp_path: Path) -> None:
    r = runner.invoke(app, ["script", "validate", str(SAMPLE)])
    assert r.exit_code == 0 and "OK saved" in r.output and (inited / "output/ep_001/script.json").exists()
    import json

    data = json.loads(SAMPLE.read_text(encoding="utf-8"))
    data["banter"] = data["banter"][:1]
    short = tmp_path / "short.json"
    short.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    r = runner.invoke(app, ["script", "validate", str(short)])
    assert r.exit_code == 1 and "DURATION_TOO_SHORT" in r.output


def test_script_validate_errors(inited: Path, root: Path) -> None:
    assert runner.invoke(app, ["script", "validate", str(root / "missing.json")]).exit_code == 1


def test_script_validate_without_init(root: Path) -> None:
    assert runner.invoke(app, ["script", "validate", str(SAMPLE)]).exit_code == 1


# ------------------------------------------------------------ phase 3 commands
class _RenderRunner:
    def __init__(self, duration: str = "72.5") -> None:
        self.duration = duration

    def run(self, cmd: list[str]) -> str:
        if cmd[0] == "ffprobe":
            return self.duration
        if "-af" in cmd:
            shutil.copyfile(cmd[cmd.index("-i") + 1], cmd[-1])
        elif cmd[0] == "ffmpeg" and "concat" not in cmd:
            Path(cmd[-1]).write_bytes(b"x")
        return ""


@pytest.fixture
def ready(inited: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    assert runner.invoke(app, ["assets", "generate", "--only", "scenes"]).exit_code == 0
    monkeypatch.setattr(cli, "make_runner", lambda: _RenderRunner())
    return inited


def test_render_command(ready: Path) -> None:
    r = runner.invoke(app, ["render", "--script", str(SAMPLE), "--dry-run"])
    assert r.exit_code == 0 and "72.5s" in r.output and (ready / "output/ep_001/render_report.json").exists()


def test_render_out_dir_name_sets_episode(ready: Path, tmp_path: Path) -> None:
    r = runner.invoke(app, ["render", "--script", str(SAMPLE), "--dry-run", "--out-dir", str(tmp_path / "ep_007")])
    assert r.exit_code == 0 and (tmp_path / "ep_007/ep_007_final.mp4").exists()
    r = runner.invoke(app, ["render", "--script", str(SAMPLE), "--dry-run", "--out-dir", str(tmp_path / "custom")])
    assert r.exit_code == 0 and (tmp_path / "custom/ep_001_final.mp4").exists()


def test_render_rejects_invalid_script_and_short_result(
    ready: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    data = json.loads(SAMPLE.read_text(encoding="utf-8"))
    data["banter"] = data["banter"][:1]
    short = tmp_path / "short.json"
    short.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    r = runner.invoke(app, ["render", "--script", str(short), "--dry-run"])
    assert r.exit_code == 1 and "DURATION_TOO_SHORT" in r.output
    monkeypatch.setattr(cli, "make_runner", lambda: _RenderRunner("58.0"))
    r = runner.invoke(app, ["render", "--script", str(SAMPLE), "--dry-run"])
    assert r.exit_code == 1 and "shorter than the 61s minimum" in r.output


def test_render_without_init(root: Path) -> None:
    assert runner.invoke(app, ["render", "--script", str(SAMPLE), "--dry-run"]).exit_code == 1


def test_stage_command(ready: Path) -> None:
    assert runner.invoke(app, ["stage", "bogus", "--script", str(SAMPLE)]).exit_code == 1
    assert runner.invoke(app, ["stage", "edit", "--script", str(SAMPLE), "--dry-run"]).exit_code == 1
    r = runner.invoke(app, ["stage", "tts", "--script", str(SAMPLE), "--dry-run"])
    assert r.exit_code == 0 and "dialogue" in r.output
    assert "0 clips" in runner.invoke(app, ["stage", "lipsync", "--script", str(SAMPLE), "--dry-run"]).output
    assert "OK" in runner.invoke(app, ["stage", "edit", "--script", str(SAMPLE), "--dry-run"]).output


def test_lore_commit_command(ready: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    r = runner.invoke(app, ["lore", "commit", "--script", str(SAMPLE), "--video", str(video)])
    assert r.exit_code == 0 and "episode 1 committed" in r.output
    monkeypatch.setattr(cli, "make_runner", lambda: _RenderRunner("60.0"))
    r = runner.invoke(app, ["lore", "commit", "--script", str(SAMPLE), "--video", str(video)])
    assert r.exit_code == 1 and "shorter than the 61s minimum" in r.output


def test_make_runner_default() -> None:
    from vcu_studio.core.runner import SubprocessRunner

    assert isinstance(cli.make_runner(), SubprocessRunner)


# ------------------------------------------------------------ phase 4 commands
def test_mcp_command(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Path] = []
    monkeypatch.setattr(cli, "run_server", seen.append)
    assert runner.invoke(app, ["mcp"]).exit_code == 0 and len(seen) == 1
    assert runner.invoke(app, ["mcp", "--transport", "sse"]).exit_code != 0  # SSE is gone
    assert runner.invoke(app, ["install-sandbox"]).exit_code != 0


def test_mcp_doctor(inited: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    r = runner.invoke(app, ["mcp-doctor"])
    assert r.exit_code == 0 and "16 tools, 5 resources, 1 prompt" in r.output
    monkeypatch.setattr(cli.mcp_server, "EXPECTED", (1, 1, 1))
    assert runner.invoke(app, ["mcp-doctor"]).exit_code == 1


def test_tiktok_auth_check(root: Path) -> None:
    assert runner.invoke(app, ["tiktok", "auth-check"]).exit_code == 1
    (root / "data").mkdir(exist_ok=True)
    (root / "data/tiktok_cookies.txt").write_text(".tiktok.com\tTRUE\t/\tTRUE\t0\tsessionid\tabc\n")
    r = runner.invoke(app, ["tiktok", "auth-check"])
    assert r.exit_code == 0 and "OK" in r.output


def test_tiktok_upload_command(ready: Path, tmp_path: Path) -> None:
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    r = runner.invoke(
        app, ["tiktok", "upload", "--video", str(video), "--caption", "Hi", "--hashtags", "#a", "--dry-run"]
    )
    assert r.exit_code == 0 and '"visibility": "private"' in r.output
    r = runner.invoke(app, ["tiktok", "upload", "--video", str(video), "--caption", "Hi", "--public", "--dry-run"])
    assert r.exit_code == 0 and '"visibility": "public"' in r.output
    bad = runner.invoke(app, ["tiktok", "upload", "--video", str(tmp_path / "no.mp4"), "--caption", "Hi", "--dry-run"])
    assert bad.exit_code == 1


def test_docs_list_and_check(root: Path) -> None:
    d = root / "docs"
    d.mkdir()
    shutil.copy(Path(__file__).resolve().parents[2] / "docs" / "architecture.md", d / "architecture.md")
    listed = runner.invoke(app, ["docs", "list"])
    assert listed.exit_code == 0 and "docs/architecture.md" in listed.output and "missing" in listed.output
    bad = runner.invoke(app, ["docs", "check"])
    assert bad.exit_code == 1 and "docs/user-guide.md: missing" in bad.output
    (root / "AGENT.md").write_text("rules", encoding="utf-8")  # the docs link back to it
    for name in ("architecture.md", "architecture.html", "user-guide.md", "user-guide.html"):
        shutil.copy(Path(__file__).resolve().parents[2] / "docs" / name, d / name)
    ok = runner.invoke(app, ["docs", "check"])
    assert ok.exit_code == 0 and "docs OK" in ok.output


def test_web_command(inited: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, int]] = []
    monkeypatch.setattr(cli, "serve_web", lambda root, host, port: seen.append((host, port)))
    assert runner.invoke(app, ["web"]).exit_code == 0
    assert runner.invoke(app, ["web", "--host", "0.0.0.0", "--port", "9001"]).exit_code == 0
    assert seen == [("127.0.0.1", 8765), ("0.0.0.0", 9001)]


def test_craft_commands(inited: Path, sample_script: dict) -> None:  # type: ignore[type-arg]
    url = "https://vnexpress.net/a.html"
    r = runner.invoke(app, ["craft", "analyze", "--title", "Lừa đảo qua app đầu tư", "--url", url])
    assert r.exit_code == 0 and "lua_dao_online" in r.output
    assert runner.invoke(app, ["craft", "analyze", "--title", "x", "--url", "https://ex.vn"]).exit_code == 1
    r = runner.invoke(app, ["craft", "plan", "--title", "Lừa đảo qua app đầu tư", "--url", url])
    assert r.exit_code == 0 and "logline" in r.output
    r = runner.invoke(app, ["craft", "voices", "--chars", "ba_tam"])
    assert r.exit_code == 0 and "Ghi sổ" in r.output
    script = inited / "s.json"
    script.write_text(json.dumps(sample_script), encoding="utf-8")
    r = runner.invoke(app, ["craft", "review", "--script", str(script)])
    assert r.exit_code == 1 and "SOURCES_OFFICIAL" in r.output
    r = runner.invoke(app, ["craft", "actions", "--script", str(script)])
    assert r.exit_code == 0 and "wide" in r.output


def test_assets_generate_reports_quality_warnings(inited: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An angle that still fails the quality gate after every re-roll must be reported, not accepted silently."""
    real = cli.generate_assets

    def flagged(*args: Any, **kwargs: Any) -> Any:
        return [r.model_copy(update={"warning": "angle drifted from its master"}) for r in real(*args, **kwargs)]

    monkeypatch.setattr(cli, "generate_assets", flagged)
    r = runner.invoke(app, ["assets", "generate", "--only", "scenes", "--id", "tap_hoa_ba_tam"])
    assert r.exit_code == 0 and "QC warning tap_hoa_ba_tam/" in r.output and "drifted" in r.output


def test_storyboard_command(ready: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from vcu_studio.engines.pipeline import Pipeline
    from vcu_studio.engines.storyboard import Storyboard

    r = runner.invoke(app, ["storyboard", "--script", str(SAMPLE), "--dry-run"])
    assert r.exit_code == 1 and "video engine" in r.output
    board = Storyboard(frames=[ready / "a.png", ready / "a.png", ready / "b.png"], sheet=ready / "sheet.png")
    monkeypatch.setattr(Pipeline, "stage_storyboard", lambda self, script, out: board)
    r = runner.invoke(app, ["storyboard", "--script", str(SAMPLE)])
    assert r.exit_code == 0 and "3 segments, 2 pictures" in r.output and "sheet.png" in r.output


def test_qc_command_reports_only_what_needs_a_look(ready: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from vcu_studio.engines import clip_qc

    r = runner.invoke(app, ["qc", "--out-dir", str(ready / "nothing")])
    assert r.exit_code == 1 and "no clips" in r.output
    clean = clip_qc.ClipReport(clip="seg_000.mp4", frames=6)
    flagged = clip_qc.ClipReport(clip="seg_001.mp4", frames=6, warnings=["hard jump (change 40 at 1.0s)"])
    report = clip_qc.EpisodeQc(clips=[clean, flagged])
    monkeypatch.setattr(clip_qc, "check_episode", lambda out, run: report)
    r = runner.invoke(app, ["qc", "--out-dir", str(ready)])
    assert r.exit_code == 0 and "seg_001.mp4: hard jump" in r.output and "seg_000.mp4:" not in r.output
    assert "2 clips checked, 1 flagged" in r.output
    report.clips[1].problems = ["blank frame (mean=0.0, std=0.0, at 0.0s)"]
    r = runner.invoke(app, ["qc", "--out-dir", str(ready)])
    assert r.exit_code == 1 and "blank frame" in r.output


def test_farm_command(ready: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from vcu_studio.engines import farm_setup, render_farm

    out = ready / "output" / "ep_001"
    out.mkdir(parents=True)
    shutil.copyfile(SAMPLE, out / "script.json")
    r = runner.invoke(app, ["farm", str(out)])
    assert r.exit_code == 1 and "no storyboard yet" in r.output
    r = runner.invoke(app, ["farm", str(out), "--mode", "turbo"])
    assert r.exit_code == 1 and "gpu, colab or parallel" in r.output
    r = runner.invoke(app, ["farm", str(out), "--mode", "parallel", "--plan", "--no-require-storyboard"])
    assert r.exit_code == 0 and "ep 001" in r.output and "gpu, colab-1" in r.output and "nothing rendered" in r.output

    def worker(results: bool):  # type: ignore[no-untyped-def]
        def render(job: render_farm.EpisodeJob) -> render_farm.EpisodeResult:
            if not results:
                raise render_farm.WorkerLost("no quota")
            return render_farm.EpisodeResult(video=job.out_dir / "v.mp4", duration_sec=64.0, notes=["seg: hard jump"])

        return render_farm.Worker("gpu", render)

    monkeypatch.setattr(farm_setup, "build_workers", lambda *a, **k: [worker(True)])
    r = runner.invoke(app, ["farm", str(out), "--no-require-storyboard"])
    assert r.exit_code == 0 and "64.0s" in r.output and "hard jump" in r.output and "1/1 episodes done" in r.output
    assert (ready / "output" / "farm_report.json").exists()
    monkeypatch.setattr(farm_setup, "build_workers", lambda *a, **k: [worker(False)])
    r = runner.invoke(app, ["farm", str(out), "--no-require-storyboard"])
    assert r.exit_code == 1 and "0/1 episodes done" in r.output and "no quota" in r.output


def test_poster_command(ready: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from tests.unit.test_talk_video import FakeClient

    from vcu_studio.engines import season_poster

    client = FakeClient()
    monkeypatch.setattr(cli, "comfy_client", lambda url: client)  # CI has no ComfyUI: never reach for a real one
    r = runner.invoke(app, ["poster", "--season", "season_77"])
    assert r.exit_code == 1 and "no poster list" in r.output
    freed_before = client.freed
    monkeypatch.setattr(season_poster, "load_specs", lambda root, season: [])
    seen: list[Path | None] = []

    def fake(root: Path, season: str, specs: list[Any], bible: Any, c: Any, copy_to: Path | None = None) -> list[Path]:
        seen.append(copy_to)
        return [root / "output/posters/season_02/season_02_a.png"]

    monkeypatch.setattr(season_poster, "generate", fake)
    r = runner.invoke(app, ["poster", "--season", "season_02", "--copy-to", str(tmp_path / "drive")])
    assert r.exit_code == 0 and "season_02_a.png" in r.output
    assert seen == [tmp_path / "drive"] and client.freed == freed_before + 1


def test_storyboard_can_be_drawn_on_a_colab_gpu(ready: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from vcu_studio import cli
    from vcu_studio.engines.pipeline import Pipeline
    from vcu_studio.engines.storyboard import Storyboard

    board = Storyboard(frames=[ready / "a.png"], sheet=ready / "sheet.png")
    seen: dict[str, object] = {"closed": False}

    class FakeClient:
        def __init__(self, runner: object, session: str, gpu: str) -> None:
            seen["gpu"], seen["session"] = gpu, session

        def close(self) -> None:
            seen["closed"] = True

    def colab_pipeline(root: Path, run: object, client: object) -> Pipeline:
        seen["client"] = client
        pipe = cli._prepare(SAMPLE, False, None)[0]
        monkeypatch.setattr(Pipeline, "stage_storyboard", lambda self, script, out: board)
        return pipe

    monkeypatch.setattr(cli, "ColabVideoClient", FakeClient)
    monkeypatch.setattr(cli.farm_setup, "colab_pipeline", colab_pipeline)
    r = runner.invoke(app, ["storyboard", "--script", str(SAMPLE), "--colab-gpu", "T4"])
    assert r.exit_code == 0 and "1 segments, 1 pictures" in r.output
    assert seen["gpu"] == "T4" and str(seen["session"]).startswith("vcu-sb-")
    assert seen["closed"] is True and seen["client"] is not None
