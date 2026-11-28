# VCU MCP bundle - cài nhanh vào sandbox `ai-agents`

```bash
tar xzf vcu-mcp-bundle-vX.Y.Z.tar.gz && cd vcu-mcp-bundle-vX.Y.Z
./install-mcp-sandbox.sh --mode sse --url http://127.0.0.1:8766/sse
```

- Bundle chỉ chứa wheel lõi (không có PyTorch/CUDA/Playwright). Mọi việc nặng chạy trong container `vcu-studio`.
- Cấu hình tự động: `~/.claude.json`, `~/.gemini/antigravity/mcp_config.json`, `~/.codex/config.toml`, skill `vcu-director` và lệnh `/vcu-episode`.
- Kiểm tra: `vcu mcp-doctor --url http://127.0.0.1:8766/sse`, rồi `/mcp` trong claude-cli.
- Gỡ: `./uninstall-mcp-sandbox.sh`.
- Luật nội dung: mọi video > 1 phút (61–90s).
