"""Installer: wires the VCU MCP server + director skill into claude / agy / codex configs.

The server always runs inside the `vcu-studio` image: clients launch it over stdio through
`scripts/vcu-container.sh [--podman|--podman-mnt] mcp-stdio`. Nothing runs natively on the host. Stdlib only, so the
installer works with the system Python without installing anything.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

SERVER = "vcu-studio"
BEGIN = "# >>> vcu-studio >>>"
END = "# <<< vcu-studio <<<"
MANIFEST = ".vcu-studio-install.json"


class InstallError(Exception):
    pass


def _args(engine: str) -> list[str]:
    """Pin the storage chosen at install time, so the server is launched from the image that was built there."""
    return [*([f"--{engine}"] if engine else []), "mcp-stdio"]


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


def remove_json_server(path: Path) -> bool:
    if not path.exists():
        return False
    data = _load_json(path)
    removed = data.get("mcpServers", {}).pop(SERVER, None) is not None
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return removed


def remove_toml_block(path: Path) -> bool:
    if not path.exists():
        return False
    text = path.read_text(encoding="utf-8")
    if BEGIN not in text:
        return False
    head, _, rest = text.partition(BEGIN)
    _, _, tail = rest.partition(END)
    path.write_text(head.rstrip("\n") + ("\n" if head.strip() else "") + tail.lstrip("\n"), encoding="utf-8")
    return True


def set_toml_block(path: Path, launcher: str, args: list[str]) -> None:
    remove_toml_block(path)
    body = f"command = {json.dumps(launcher)}\nargs = {json.dumps(args)}"
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    sep = "" if not existing or existing.endswith("\n") else "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{existing}{sep}{BEGIN}\n[mcp_servers.{SERVER}]\n{body}\n{END}\n", encoding="utf-8")


def _copy_dir(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


def install(bundle: Path, home: Path, launcher: Path | None, engine: str = "") -> list[str]:
    if engine not in ("", "podman", "podman-mnt"):
        raise InstallError("engine must be 'podman' or 'podman-mnt'")
    if launcher is None or not launcher.is_file():
        raise InstallError(f"the path to scripts/vcu-container.sh is required, got {launcher}")
    script, args = str(launcher.resolve()), _args(engine)
    skill = bundle / "skills" / "director" / "vcu-director"
    command = bundle / "commands" / "vcu-episode.md"
    if not command.is_file():  # a repo checkout keeps it under .claude/
        command = bundle / ".claude" / "commands" / "vcu-episode.md"
    if not skill.is_dir() or not command.is_file():
        raise InstallError(f"bundle incomplete: expected {skill} and {command}")
    claude_json = home / ".claude.json"
    agy_json = home / ".gemini" / "antigravity" / "mcp_config.json"
    codex_toml = home / ".codex" / "config.toml"
    set_json_server(claude_json, {"command": script, "args": args})
    set_json_server(agy_json, {"command": script, "args": args})
    set_toml_block(codex_toml, script, args)
    claude_skill = home / ".claude" / "skills" / "vcu-director"
    agy_skill = home / ".gemini" / "antigravity" / "skills" / "vcu-director"
    _copy_dir(skill, claude_skill)
    _copy_dir(skill, agy_skill)
    claude_cmd = home / ".claude" / "commands" / "vcu-episode.md"
    claude_cmd.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(command, claude_cmd)
    installed = [str(p) for p in (claude_json, agy_json, codex_toml, claude_skill, agy_skill, claude_cmd)]
    (home / MANIFEST).write_text(json.dumps({"engine": engine, "paths": installed}, indent=2), encoding="utf-8")
    return installed


def uninstall(home: Path) -> list[str]:
    manifest = home / MANIFEST
    if not manifest.exists():
        return []
    removed: list[str] = []
    for path, action in (
        (home / ".claude.json", remove_json_server),
        (home / ".gemini" / "antigravity" / "mcp_config.json", remove_json_server),
        (home / ".codex" / "config.toml", remove_toml_block),
    ):
        if action(path):
            removed.append(str(path))
    for target in (
        home / ".claude" / "skills" / "vcu-director",
        home / ".gemini" / "antigravity" / "skills" / "vcu-director",
    ):
        if target.exists():
            shutil.rmtree(target)
            removed.append(str(target))
    command = home / ".claude" / "commands" / "vcu-episode.md"
    if command.exists():
        command.unlink()
        removed.append(str(command))
    manifest.unlink()
    return removed


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="vcu-install-mcp")
    parser.add_argument("action", choices=["install", "uninstall"])
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--launcher", type=Path)
    parser.add_argument("--engine", default="")
    parser.add_argument("--home", type=Path, default=Path.home())
    args = parser.parse_args(argv)
    try:
        if args.action == "uninstall":
            for path in uninstall(args.home):
                print(f"removed {path}")
            return 0
        for path in install(args.bundle or Path.cwd(), args.home, args.launcher, args.engine):
            print(f"installed {path}")
    except InstallError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(run(sys.argv[1:]))
