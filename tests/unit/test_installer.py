import json
from pathlib import Path

import pytest

from vcu_studio import installer
from vcu_studio.installer import InstallError, install, uninstall


@pytest.fixture
def bundle(tmp_path: Path) -> Path:
    b = tmp_path / "bundle"
    (b / "skills/director/vcu-director").mkdir(parents=True)
    (b / "skills/director/vcu-director/SKILL.md").write_text("skill")
    (b / "commands").mkdir()
    (b / "commands/vcu-episode.md").write_text("cmd")
    return b


@pytest.fixture
def home(tmp_path: Path) -> Path:
    h = tmp_path / "home"
    h.mkdir()
    return h


def test_install_sse_configures_all_three_clis(bundle: Path, home: Path) -> None:
    done = install(bundle, home, "sse", "http://127.0.0.1:8766/sse")
    claude = json.loads((home / ".claude.json").read_text())
    assert claude["mcpServers"]["vcu-studio"] == {"type": "sse", "url": "http://127.0.0.1:8766/sse"}
    agy = json.loads((home / ".gemini/antigravity/mcp_config.json").read_text())
    assert agy["mcpServers"]["vcu-studio"] == {"serverUrl": "http://127.0.0.1:8766/sse"}
    toml = (home / ".codex/config.toml").read_text()
    assert "[mcp_servers.vcu-studio]" in toml and 'url = "http://127.0.0.1:8766/sse"' in toml
    assert (home / ".claude/skills/vcu-director/SKILL.md").read_text() == "skill"
    assert (home / ".gemini/antigravity/skills/vcu-director/SKILL.md").exists()
    assert (home / ".claude/commands/vcu-episode.md").read_text() == "cmd"
    assert (home / ".vcu-studio-install.json").exists() and len(done) >= 6


def test_install_stdio_and_preserves_existing(bundle: Path, home: Path) -> None:
    (home / ".claude.json").write_text(json.dumps({"theme": "dark", "mcpServers": {"other": {"command": "x"}}}))
    (home / ".codex").mkdir()
    (home / ".codex/config.toml").write_text('model = "gpt"\n')
    install(bundle, home, "stdio", "", vcu_home="/workspace/vcu-studio")
    claude = json.loads((home / ".claude.json").read_text())
    assert claude["theme"] == "dark" and "other" in claude["mcpServers"]
    assert claude["mcpServers"]["vcu-studio"] == {
        "command": "vcu",
        "args": ["mcp"],
        "env": {"VCU_HOME": "/workspace/vcu-studio"},
    }
    toml = (home / ".codex/config.toml").read_text()
    assert toml.startswith('model = "gpt"') and 'command = "vcu"' in toml
    install(bundle, home, "stdio", "")  # without VCU_HOME
    assert "env" not in json.loads((home / ".claude.json").read_text())["mcpServers"]["vcu-studio"]


def test_install_is_idempotent(bundle: Path, home: Path) -> None:
    install(bundle, home, "sse", "http://a/sse")
    install(bundle, home, "sse", "http://b/sse")
    toml = (home / ".codex/config.toml").read_text()
    assert toml.count("[mcp_servers.vcu-studio]") == 1 and "http://b/sse" in toml and "http://a/sse" not in toml


def test_uninstall_removes_everything(bundle: Path, home: Path) -> None:
    (home / ".claude.json").write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}}))
    install(bundle, home, "sse", "http://a/sse")
    removed = uninstall(home)
    assert removed
    assert json.loads((home / ".claude.json").read_text())["mcpServers"] == {"other": {"command": "x"}}
    assert "vcu-studio" not in (home / ".codex/config.toml").read_text()
    assert not (home / ".claude/skills/vcu-director").exists()
    assert not (home / ".claude/commands/vcu-episode.md").exists()
    assert not (home / ".vcu-studio-install.json").exists()
    assert uninstall(home) == []  # nothing left, no error


def test_uninstall_tolerates_missing_files(home: Path) -> None:
    (home / ".vcu-studio-install.json").write_text("{}")
    assert uninstall(home) == []


def test_errors(bundle: Path, home: Path, tmp_path: Path) -> None:
    with pytest.raises(InstallError, match="mode"):
        install(bundle, home, "ws", "")
    with pytest.raises(InstallError, match="url"):
        install(bundle, home, "sse", "")
    with pytest.raises(InstallError, match="bundle"):
        install(tmp_path / "missing", home, "stdio", "")
    (home / ".claude.json").write_text("{ not json")
    with pytest.raises(InstallError, match="JSON"):
        install(bundle, home, "stdio", "")


def test_toml_helpers(tmp_path: Path) -> None:
    p = tmp_path / "c.toml"
    installer.remove_toml_block(p)  # missing file is fine
    p.write_text("a = 1\n")
    installer.remove_toml_block(p)
    assert p.read_text() == "a = 1\n"
