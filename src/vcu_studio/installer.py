"""Wires the three agent CLIs of the studio container to the local VCU MCP server.

The studio image ships claude, agy and codex next to the server, so each one launches `vcu mcp` directly over stdio.
The container entrypoint runs this on every start (idempotent) with the system Python: stdlib only. Nothing outside
the container is touched.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

SERVER = "vcu-studio"
VCU_BIN = "/opt/vcu-venv/bin/vcu"
BEGIN = "# >>> vcu-studio >>>"
END = "# <<< vcu-studio <<<"


class InstallError(Exception):
    pass


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InstallError(f"{path} is not valid JSON: {exc}") from exc
    return data


def set_json_server(path: Path, entry: dict[str, Any]) -> None:
    data = _load_json(path)
    data.setdefault("mcpServers", {})[SERVER] = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def remove_toml_block(path: Path) -> None:
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    if BEGIN not in text:
        return
    head, _, rest = text.partition(BEGIN)
    _, _, tail = rest.partition(END)
    path.write_text(head.rstrip("\n") + ("\n" if head.strip() else "") + tail.lstrip("\n"), encoding="utf-8")


def set_toml_block(path: Path, project: Path) -> None:
    remove_toml_block(path)
    body = f'command = "{VCU_BIN}"\nargs = ["mcp"]\nenv = {{ VCU_HOME = {json.dumps(str(project))} }}'
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    sep = "" if not existing or existing.endswith("\n") else "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{existing}{sep}{BEGIN}\n[mcp_servers.{SERVER}]\n{body}\n{END}\n", encoding="utf-8")


def _copy_dir(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


def install(bundle: Path, home: Path, project: Path) -> list[str]:
    skill = bundle / "skills" / "director" / "vcu-director"
    command = bundle / ".claude" / "commands" / "vcu-episode.md"
    if not skill.is_dir() or not command.is_file():
        raise InstallError(f"app incomplete: expected {skill} and {command}")
    entry = {"command": VCU_BIN, "args": ["mcp"], "env": {"VCU_HOME": str(project)}}
    claude_json = home / ".claude.json"
    agy_json = home / ".gemini" / "config" / "mcp_config.json"
    codex_toml = home / ".codex" / "config.toml"
    set_json_server(claude_json, {"type": "stdio", **entry})
    set_json_server(agy_json, entry)
    set_toml_block(codex_toml, project)
    claude_skill = home / ".claude" / "skills" / "vcu-director"
    agy_skill = home / ".gemini" / "config" / "skills" / "vcu-director"
    _copy_dir(skill, claude_skill)
    _copy_dir(skill, agy_skill)
    claude_cmd = home / ".claude" / "commands" / "vcu-episode.md"
    claude_cmd.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(command, claude_cmd)
    return [str(p) for p in (claude_json, agy_json, codex_toml, claude_skill, agy_skill, claude_cmd)]


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="vcu-wire-agents")
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--home", type=Path, default=Path.home())
    parser.add_argument("--project", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        for path in install(args.bundle, args.home, args.project):
            print(f"wired {path}")
    except InstallError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(run(sys.argv[1:]))
