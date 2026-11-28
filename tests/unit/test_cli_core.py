from pathlib import Path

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
    assert r.exit_code == 0 and "10" in r.output and "7" in r.output
    assert (root / "config.yaml").exists()
    r2 = runner.invoke(app, ["init", "--from-html", str(proposal_path)])
    assert r2.exit_code == 1 and "already exist" in r2.output
    assert runner.invoke(app, ["init", "--from-html", str(proposal_path), "--force"]).exit_code == 0


def test_init_missing_file(root: Path) -> None:
    r = runner.invoke(app, ["init", "--from-html", str(root / "no.html")])
    assert r.exit_code == 1 and "not found" in r.output


def test_init_keeps_existing_config(root: Path, proposal_path: Path) -> None:
    (root / "config.yaml").write_text("mcp_port: 9999\n")
    runner.invoke(app, ["init", "--from-html", str(proposal_path)])
    assert load_config(root).mcp_port == 9999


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
    assert gen.exit_code == 0 and "37" in gen.output
    ok = runner.invoke(app, ["assets", "check"])
    assert ok.exit_code == 0 and "warn" in ok.output.lower()
    (inited / "assets" / "voices").mkdir(parents=True, exist_ok=True)
    for cid in ["cau_vang"]:
        (inited / "assets" / "voices" / f"{cid}.wav").write_bytes(b"RIFF")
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


def test_assets_generate_uses_config_backend(inited: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    real = image_gen.make_backend

    def spy(name: str, root: Path, cfg: object):  # type: ignore[no-untyped-def]
        seen.append(name)
        return real("placeholder", root, cfg)  # type: ignore[arg-type]

    monkeypatch.setattr(image_gen, "make_backend", spy)
    runner.invoke(app, ["assets", "generate", "--only", "scenes", "--id", "tap_hoa_ba_tam"])
    assert seen == ["placeholder"]


def test_main_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[int] = []
    monkeypatch.setattr(cli, "app", lambda: called.append(1))
    cli.main()
    assert called == [1]
