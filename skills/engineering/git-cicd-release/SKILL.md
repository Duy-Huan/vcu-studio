---
name: git-cicd-release
description: Kỹ năng git-cicd-release của dự án VCU Studio (Anh em Vườn Cừa). Đọc trước khi làm việc liên quan.
---
# git-cicd-release

## Quy tắc cốt lõi
- Video luôn 61–90s (xem `core/duration_policy.py`).
- Test trước, 100% coverage, thực thi trong container `vcu-studio` (`scripts/vcu-container.sh`).

## Evolution Log & Pitfalls
- (khởi tạo Phase 0)
- Bundle = `packaging/build_mcp_bundle.sh X.Y.Z` (env `VCU_DIST_DIR`, `VCU_PYTHON`); needs hatchling in the venv because it builds with `--no-build-isolation`.
- Rule: always `git fetch --all --prune && git pull --ff-only` before starting work and fetch again before pushing (assets may be pushed from the local RTX 3060 machine).
- GitHub Actions chỉ chạy gate CPU (ruff, mypy, pytest unit/integration/regression 100% coverage, bundle MCP). Không build image CUDA, không chạy GPU/ComfyUI/render trên runner (yêu cầu người dùng 2026-11-28). Video `output/` không bao giờ commit.
