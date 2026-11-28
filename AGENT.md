# AGENT.md — Luật phát triển VCU Studio ("Anh em Vườn Cừa")

Hard constraints cho mọi AI Agent (Claude Code / Antigravity / Codex). `CLAUDE.md` là symlink tới file này.

## 0. Luật nội dung số 1: MỌI VIDEO PHẢI DÀI HƠN 1 PHÚT
- Cửa sổ cứng: **61s ≤ duration ≤ 90s** (mục tiêu 68–78s). Nguồn chân lý duy nhất: `core/duration_policy.py`.
- `min_sec` không bao giờ được cấu hình ≤ 60. Không được hạ ngưỡng để "cho test pass".
- Bốn chốt chặn bắt buộc: (1) brief yêu cầu 185–250 từ; (2) `validate_and_save_script` từ chối kịch bản ngoài cửa sổ;
  (3) `video_editor` tự kéo dài tới ≥ 61.5s rồi `ffprobe` gate; (4) `tiktok_uploader` từ chối file < 61s.
- Test hồi quy: `tests/regression/test_regression_duration_rule.py` phải luôn xanh.

## 0b. Đồng bộ repo TRƯỚC KHI làm việc (bắt buộc)
- Mở đầu mỗi phiên/task: `git fetch --all --prune` rồi `git pull --ff-only` trên nhánh đang làm (và kiểm tra `git status` sạch).
- Nếu nhánh có commit mới từ máy khác (ví dụ ảnh/hậu kỳ sinh trên máy local), phải pull về trước khi sửa code để tránh xung đột.
- Nếu `pull --ff-only` thất bại: dừng lại, `git fetch` + `git merge --no-edit origin/<nhánh>` rồi chạy lại toàn bộ CI gate; không force-push.
- Trước khi push: fetch lại một lần nữa, đảm bảo không bị lệch với remote.

## 1. Thực thi cô lập
Cài đặt/test/render chạy trong container `devapp` (`scripts/devapp-exec.sh`). Không cài GPU lib lên host.
(Môi trường cloud không GPU: dùng venv CPU `/opt/vcu-venv`, adapter GPU được fake.)

## 2. Strict TDD (Red → Green → Refactor)
Viết test trong `tests/` trước, xác nhận RED, rồi mới viết `src/vcu_studio/`. Mỗi commit:
`pytest` (100% line + branch), `ruff check`, `ruff format --check`, `mypy --strict`.
Adapter phần cứng/ngoài (CUDA, FFmpeg, Playwright, RSS, ComfyUI) đi qua Protocol + DI. Chỉ `# pragma: no cover` cho `__main__` và `TYPE_CHECKING`.

## 3. Skills tiến hóa
Đọc `skills/` trước mỗi task; cập nhật `## Evolution Log & Pitfalls` trong cùng commit khi gặp bài học mới.

## 4. Git
`main` = release gắn tag `vX.Y.Z`, cấm commit trực tiếp. `dev` = tích hợp. Conventional Commits.
(Phiên cloud hiện tại commit lên nhánh được giao `claude/clever-faraday-ay1h8o`.)

## 5. Vũ trụ Vườn Cừa
Kênh TikTok: **Anh em Vườn Cừa**. Mỗi tập độc lập nhưng phải: trả 1 `open_setup` cũ, cài 1 setup mới ở Post-Credit,
nhắc ≥1 Easter Egg (sổ nợ/sự kiện cũ). Tập 12/24/36 là crossover đủ 10 nhân vật.

## 6. An toàn TikTok
Mặc định `private`; `public` chỉ khi cờ tường minh; luôn có `--dry-run`; bật nhãn AI-generated.
