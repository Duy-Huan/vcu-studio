# VCU Studio

Xưởng dựng video cho kênh TikTok **Anh em Vườn Cừa**: sitcom châm biếm thời sự, mọi video dài 61–90 giây, chạy hoàn
toàn trong container `vcu-studio` (Podman + GPU NVIDIA).

## Cài đặt nhanh

```bash
scripts/vcu-container.sh --podman-mnt studio build --output ~/Videos/vcu   # hoặc --podman (cần khoảng 200 GB trống)
scripts/vcu-container.sh studio claude                                     # hoặc agy · codex
```

Claude CLI, Antigravity CLI, Codex và MCP server `vcu-studio` đều chạy **bên trong** container `vcu-studio`, tách khỏi
máy host. Video thành phẩm nằm trong thư mục bạn truyền ở `--output`. Container phát triển là `vcu-studio-dev`.

## Tài liệu

- [Hướng dẫn sử dụng](docs/user-guide.md) — yêu cầu máy, chọn kho, cài đặt, chuyển kho, gỡ cài đặt, quy trình làm tập.
- [Kiến trúc](docs/architecture.md) — flow chính end-to-end và danh sách mô hình.
- [Lộ trình](docs/ROADMAP.md) · [Cốt truyện mùa 1](docs/story/season1-main-arc.md) · [Luật phát triển](AGENT.md)
