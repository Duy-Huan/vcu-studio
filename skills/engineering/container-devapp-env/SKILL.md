---
name: container-devapp-env
description: Kỹ năng container-devapp-env của dự án VCU Studio (Anh em Vườn Cừa). Đọc trước khi làm việc liên quan.
---
# container-devapp-env

## Quy tắc cốt lõi
- Video luôn 61–90s (xem `core/duration_policy.py`).
- Test trước, 100% coverage, thực thi trong devapp.

## Evolution Log & Pitfalls
- (khởi tạo Phase 0)
- Cloud sandbox has no podman/GPU: use `/opt/vcu-venv` + CPU ffmpeg (libx264). GPU-only code stays behind Protocols and is covered with fakes.
