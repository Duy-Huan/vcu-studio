"""The Bearer token that protects the MCP endpoint of the factory (data/mcp_token, readable by the owner only)."""

from __future__ import annotations

import hmac
import json
import os
import secrets
from pathlib import Path

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

TOKEN_FILE = "mcp_token"


def token_path(root: Path) -> Path:
    return root / "data" / TOKEN_FILE


def ensure_token(root: Path, rotate: bool = False) -> str:
    """The current token; a new one when there is none yet or `rotate` is set (old clients stop working at once)."""
    path = token_path(root)
    if path.exists() and not rotate:
        return path.read_text(encoding="utf-8").strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as out:
        out.write(token + "\n")
    os.chmod(path, 0o600)
    return token


def valid(root: Path, header: str | None) -> bool:
    """`Authorization: Bearer <token>` with the current token (compared in constant time)."""
    path = token_path(root)
    if not header or not header.startswith("Bearer ") or not path.exists():
        return False
    return hmac.compare_digest(header[7:].strip().encode(), path.read_text(encoding="utf-8").strip().encode())


class BearerAuth:
    """ASGI middleware: only requests with the token reach the MCP app; the token file is read on every request, so a
    rotation takes effect immediately."""

    def __init__(self, app: ASGIApp, root: Path, protect: str = "/mcp") -> None:
        self.app, self.root, self.protect = app, root, protect

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"].startswith(self.protect):
            header = dict(scope["headers"]).get(b"authorization", b"").decode("latin-1")
            if not valid(self.root, header):
                reply = JSONResponse({"error": "unauthorized: send 'Authorization: Bearer <token>'"}, status_code=401)
                await reply(scope, receive, send)
                return
        await self.app(scope, receive, send)


def snippets(url: str, token: str) -> dict[str, str]:
    """Ready-to-paste connection settings for the AI clients (formats from their current documentation)."""
    return {
        "claude": f'claude mcp add --transport http vcu-factory {url} --header "Authorization: Bearer {token}"',
        "antigravity": json.dumps(
            {"mcpServers": {"vcu-factory": {"serverUrl": url, "headers": {"Authorization": f"Bearer {token}"}}}},
            indent=2,
        ),
        "codex": f'# export VCU_FACTORY_TOKEN={token}\n[mcp_servers.vcu-factory]\nurl = "{url}"\nbearer_token_env_var = "VCU_FACTORY_TOKEN"',
    }
