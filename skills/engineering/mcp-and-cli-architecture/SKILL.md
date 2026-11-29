---
name: mcp-and-cli-architecture
description: Kỹ năng mcp-and-cli-architecture của dự án VCU Studio (Anh em Vườn Cừa). Đọc trước khi làm việc liên quan.
---
# mcp-and-cli-architecture

## Quy tắc cốt lõi
- Video luôn 61–90s (xem `core/duration_policy.py`).
- Test trước, 100% coverage, thực thi trong container `vcu-studio` (`scripts/vcu-container.sh`).

## Evolution Log & Pitfalls
- (khởi tạo Phase 0)
- CLI tests monkeypatch module attributes (`news_scraper.default_fetcher`, `image_gen.make_backend`), so CLI code must call them via the module, never `from x import f`.
- `shutil.which` must be looked up at call time (not as a default arg) so tests can monkeypatch it.
- mcp 2.x renamed FastMCP -> MCPServer; the project pins `mcp[cli]>=1.9,<2` (FastMCP). Tools return JSON strings; all errors go through `service.safe` -> `{"ok": false, "error", "code"}`.
- Test MCP two ways: FastMCP API (`list_tools`, `call_tool`, `read_resource`) and a real stdio subprocess (`python -m vcu_studio.cli mcp`).
- Multi-line Protocol method defs break coverage exclusion; keep Protocol methods single-line (use a model argument such as `UploadJob`).
- Installer logic lives in `installer.py` (stdlib only, 100% tested), run by `vcu-container.sh install-mcp`. The server only runs inside the image; SSE and host-native installs were removed on 2026-11-29.
