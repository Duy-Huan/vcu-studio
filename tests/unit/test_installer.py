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


@pytest.fixture
def launcher(tmp_path: Path) -> Path:
    path = tmp_path / "scripts" / "vcu-container.sh"
    path.parent.mkdir(parents=True)
    path.write_text("#!/bin/sh\n")
    return path


@pytest.mark.parametrize(
    ("engine", "args"),
    [("", ["mcp-stdio"]), ("podman", ["--podman", "mcp-stdio"]), ("podman-mnt", ["--podman-mnt", "mcp-stdio"])],
)
def test_install_registers_the_containerised_server_for_all_three_clis(
    bundle: Path, home: Path, launcher: Path, engine: str, args: list[str]
) -> None:
    done = install(bundle, home, launcher, engine)
    want = {"command": str(launcher), "args": args}
    for rel in (".claude.json", ".gemini/antigravity/mcp_config.json"):
        assert json.loads((home / rel).read_text())["mcpServers"]["vcu-studio"] == want
    toml = (home / ".codex/config.toml").read_text()
    assert "[mcp_servers.vcu-studio]" in toml and f'command = "{launcher}"' in toml
    assert f"args = {json.dumps(args)}" in toml and "url" not in toml
    assert (home / ".claude/skills/vcu-director/SKILL.md").read_text() == "skill"
    assert (home / ".gemini/antigravity/skills/vcu-director/SKILL.md").exists()
    assert (home / ".claude/commands/vcu-episode.md").read_text() == "cmd"
    assert (home / ".vcu-studio-install.json").exists() and len(done) >= 6


def test_install_preserves_existing_settings_and_replaces_an_old_sse_entry(
    bundle: Path, home: Path, launcher: Path
) -> None:
    old = {"theme": "dark", "mcpServers": {"other": {"command": "x"}, "vcu-studio": {"type": "sse", "url": "u"}}}
    (home / ".claude.json").write_text(json.dumps(old))
    (home / ".codex").mkdir()
    (home / ".codex/config.toml").write_text('model = "gpt"\n')
    install(bundle, home, launcher)
    install(bundle, home, launcher)  # reinstalling is idempotent
    claude = json.loads((home / ".claude.json").read_text())
    assert claude["theme"] == "dark" and "other" in claude["mcpServers"]
    assert (
        claude["mcpServers"]["vcu-studio"]["args"] == ["mcp-stdio"] and "url" not in claude["mcpServers"]["vcu-studio"]
    )
    toml = (home / ".codex/config.toml").read_text()
    assert toml.startswith('model = "gpt"') and toml.count("[mcp_servers.vcu-studio]") == 1


def test_install_needs_the_launcher_script_and_a_known_engine(
    bundle: Path, home: Path, launcher: Path, tmp_path: Path
) -> None:
    for missing in (None, tmp_path / "nope.sh"):
        with pytest.raises(InstallError, match="vcu-container.sh"):
            install(bundle, home, missing)
    with pytest.raises(InstallError, match="engine"):
        install(bundle, home, launcher, "docker")
    assert not (home / ".claude.json").exists()


def test_install_is_idempotent(bundle: Path, home: Path, launcher: Path) -> None:
    install(bundle, home, launcher)
    install(bundle, home, launcher)
    toml = (home / ".codex/config.toml").read_text()
    assert toml.count("[mcp_servers.vcu-studio]") == 1


def test_uninstall_removes_everything(bundle: Path, home: Path, launcher: Path) -> None:
    (home / ".claude.json").write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}}))
    install(bundle, home, launcher)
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


def test_errors(bundle: Path, home: Path, tmp_path: Path, launcher: Path) -> None:
    with pytest.raises(InstallError, match="bundle"):
        install(tmp_path / "missing", home, launcher)
    (home / ".claude.json").write_text("{ not json")
    with pytest.raises(InstallError, match="JSON"):
        install(bundle, home, launcher)


def test_toml_helpers(tmp_path: Path) -> None:
    p = tmp_path / "c.toml"
    installer.remove_toml_block(p)  # missing file is fine
    p.write_text("a = 1\n")
    installer.remove_toml_block(p)
    assert p.read_text() == "a = 1\n"


def test_repo_checkout_is_a_valid_bundle(bundle: Path, home: Path, launcher: Path) -> None:
    (bundle / ".claude").mkdir()
    (bundle / "commands").rename(bundle / ".claude" / "commands")
    install(bundle, home, launcher)
    assert (home / ".claude/commands/vcu-episode.md").read_text() == "cmd"


def test_module_entry_point_installs_and_uninstalls(
    bundle: Path, home: Path, launcher: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["install", "--bundle", str(bundle), "--launcher", str(launcher), "--home", str(home)]
    assert installer.run(args) == 0 and "installed" in capsys.readouterr().out
    assert installer.run(["uninstall", "--home", str(home)]) == 0 and "removed" in capsys.readouterr().out
    assert installer.run(["install", "--bundle", str(bundle), "--home", str(home)]) == 1
    assert "vcu-container.sh" in capsys.readouterr().err
