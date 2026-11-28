"""Sandbox installer: wires the VCU MCP server + director skill into claude / agy / codex configs."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

SERVER = "vcu-studio"
BEGIN = "# >>> vcu-studio >>>"
END = "# <<< vcu-studio <<<"
MANIFEST = ".vcu-studio-install.json"


class InstallError(Exception):
    pass


def _entry(client: str, mode: str, url: str, vcu_home: str | None) -> dict[str, Any]:
    if mode == "sse":
        return {"type": "sse", "url": url} if client == "claude" else {"serverUrl": url}
    entry: dict[str, Any] = {"command": "vcu", "args": ["mcp"]}
    if vcu_home:
        entry["env"] = {"VCU_HOME": vcu_home}
    return entry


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


def set_toml_block(path: Path, mode: str, url: str) -> None:
    remove_toml_block(path)
    body = f'url = "{url}"' if mode == "sse" else 'command = "vcu"\nargs = ["mcp"]'
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    sep = "" if not existing or existing.endswith("\n") else "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{existing}{sep}{BEGIN}\n[mcp_servers.{SERVER}]\n{body}\n{END}\n", encoding="utf-8")


def _copy_dir(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


def install(bundle: Path, home: Path, mode: str, url: str, vcu_home: str | None = None) -> list[str]:
    if mode not in ("sse", "stdio"):
        raise InstallError("mode must be 'sse' or 'stdio'")
    if mode == "sse" and not url:
        raise InstallError("sse mode needs a url (e.g. http://127.0.0.1:8766/sse)")
    skill = bundle / "skills" / "director" / "vcu-director"
    command = bundle / "commands" / "vcu-episode.md"
    if not skill.is_dir() or not command.is_file():
        raise InstallError(f"bundle incomplete: expected {skill} and {command}")
    claude_json = home / ".claude.json"
    agy_json = home / ".gemini" / "antigravity" / "mcp_config.json"
    codex_toml = home / ".codex" / "config.toml"
    set_json_server(claude_json, _entry("claude", mode, url, vcu_home))
    set_json_server(agy_json, _entry("agy", mode, url, vcu_home))
    set_toml_block(codex_toml, mode, url)
    claude_skill = home / ".claude" / "skills" / "vcu-director"
    agy_skill = home / ".gemini" / "antigravity" / "skills" / "vcu-director"
    _copy_dir(skill, claude_skill)
    _copy_dir(skill, agy_skill)
    claude_cmd = home / ".claude" / "commands" / "vcu-episode.md"
    claude_cmd.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(command, claude_cmd)
    installed = [str(p) for p in (claude_json, agy_json, codex_toml, claude_skill, agy_skill, claude_cmd)]
    (home / MANIFEST).write_text(json.dumps({"mode": mode, "paths": installed}, indent=2), encoding="utf-8")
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
