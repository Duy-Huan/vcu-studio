"""Agent wiring inside the studio container: claude, agy and codex all talk to the local `vcu mcp`."""

import json
from pathlib import Path

import pytest

from vcu_studio import installer
from vcu_studio.installer import InstallError, install

SERVER = {"command": "/opt/vcu-venv/bin/vcu", "args": ["mcp"], "env": {"VCU_HOME": "/home/studio/project"}}
PROJECT = Path("/home/studio/project")


@pytest.fixture
def bundle(tmp_path: Path) -> Path:
    b = tmp_path / "app"
    (b / "skills/director/vcu-director").mkdir(parents=True)
    (b / "skills/director/vcu-director/SKILL.md").write_text("skill")
    (b / ".claude/commands").mkdir(parents=True)
    (b / ".claude/commands/vcu-episode.md").write_text("cmd")
    return b


@pytest.fixture
def home(tmp_path: Path) -> Path:
    h = tmp_path / "home"
    h.mkdir()
    return h


def test_each_cli_gets_the_server_where_it_really_reads_it(bundle: Path, home: Path) -> None:
    """Paths verified with `<cli> mcp add` inside the image (2026-11-29)."""
    done = install(bundle, home, PROJECT)
    claude = json.loads((home / ".claude.json").read_text())["mcpServers"]["vcu-studio"]
    assert claude == {"type": "stdio", **SERVER}
    agy = json.loads((home / ".gemini/config/mcp_config.json").read_text())["mcpServers"]["vcu-studio"]
    assert agy == SERVER
    toml = (home / ".codex/config.toml").read_text()
    assert '[mcp_servers.vcu-studio]\ncommand = "/opt/vcu-venv/bin/vcu"\nargs = ["mcp"]' in toml
    assert 'env = { VCU_HOME = "/home/studio/project" }' in toml
    for skills in (".claude/skills", ".gemini/config/skills"):
        assert (home / skills / "vcu-director/SKILL.md").read_text() == "skill"
    assert (home / ".claude/commands/vcu-episode.md").read_text() == "cmd" and len(done) == 6


def test_restarting_the_container_keeps_the_users_own_settings(bundle: Path, home: Path) -> None:
    (home / ".claude.json").write_text(json.dumps({"theme": "dark", "mcpServers": {"other": {"command": "x"}}}))
    (home / ".codex").mkdir()
    (home / ".codex/config.toml").write_text('model = "gpt"\n')
    install(bundle, home, PROJECT)
    install(bundle, home, PROJECT)  # runs on every container start
    claude = json.loads((home / ".claude.json").read_text())
    assert claude["theme"] == "dark" and "other" in claude["mcpServers"]
    toml = (home / ".codex/config.toml").read_text()
    assert toml.startswith('model = "gpt"') and toml.count("[mcp_servers.vcu-studio]") == 1


def test_errors(bundle: Path, home: Path, tmp_path: Path) -> None:
    with pytest.raises(InstallError, match="incomplete"):
        install(tmp_path / "missing", home, PROJECT)
    (home / ".claude.json").write_text("{ not json")
    with pytest.raises(InstallError, match="JSON"):
        install(bundle, home, PROJECT)


def test_entry_point(bundle: Path, home: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    args = ["--bundle", str(bundle), "--home", str(home), "--project", str(PROJECT)]
    assert installer.run(args) == 0 and "wired" in capsys.readouterr().out
    assert installer.run(["--bundle", str(tmp_path / "no"), "--home", str(home), "--project", "/p"]) == 1
    assert "incomplete" in capsys.readouterr().err
