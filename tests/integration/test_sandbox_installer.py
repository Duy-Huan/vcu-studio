"""Build the real MCP bundle and install it into a fake `ai-agents` home."""

import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def sh(cmd: list[str], **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=True, env={**os.environ, **env})


def test_build_install_uninstall(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    out = sh([str(REPO / "packaging/build_mcp_bundle.sh"), "9.9.9"], VCU_DIST_DIR=str(dist), VCU_PYTHON=sys.executable)
    tarball = dist / "vcu-mcp-bundle-v9.9.9.tar.gz"
    assert tarball.exists() and str(tarball) in out.stdout
    with tarfile.open(tarball) as tf:
        names = tf.getnames()
        tf.extractall(tmp_path / "x", filter="data")
    top = "vcu-mcp-bundle-v9.9.9"
    assert any(n.startswith(f"{top}/vcu_studio-") and n.endswith(".whl") for n in names)
    for required in (
        "install-mcp-sandbox.sh",
        "uninstall-mcp-sandbox.sh",
        "README-SANDBOX.md",
        "commands/vcu-episode.md",
        "skills/director/vcu-director/SKILL.md",
    ):
        assert f"{top}/{required}" in names, required
    assert not any("torch" in n or "playwright" in n for n in names)

    bundle, home = tmp_path / "x" / top, tmp_path / "home"
    vcu = str(Path(sys.executable).parent / "vcu")
    sh(
        [
            str(bundle / "install-mcp-sandbox.sh"),
            "--skip-pip",
            "--home",
            str(home),
            "--mode",
            "sse",
            "--url",
            "http://127.0.0.1:8766/sse",
        ],
        VCU_BIN=vcu,
        VCU_HOME=str(tmp_path),
    )
    assert json.loads((home / ".claude.json").read_text())["mcpServers"]["vcu-studio"]["type"] == "sse"
    assert (home / ".claude/commands/vcu-episode.md").exists() and (home / ".codex/config.toml").exists()
    sh([str(bundle / "uninstall-mcp-sandbox.sh"), "--home", str(home)], VCU_BIN=vcu, VCU_HOME=str(tmp_path))
    assert not (home / ".claude/commands/vcu-episode.md").exists()
