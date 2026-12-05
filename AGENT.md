# AGENT.md — Luật phát triển VCU Studio ("Anh em Vườn Cừa")

Hard constraints cho mọi AI Agent (Claude Code / Antigravity / Codex). `CLAUDE.md` là symlink tới file này.

## 0. Luật nội dung số 1: MỌI VIDEO PHẢI DÀI HƠN 1 PHÚT
- Cửa sổ cứng: **61s ≤ duration ≤ 120s** (`duration.max_sec` trong `config.yaml`, đã nâng từ 90s theo quyết định của chủ kênh 2026-12-03; mục tiêu 68–78s). Nguồn chân lý duy nhất: `core/duration_policy.py`.
- `min_sec` không bao giờ được cấu hình ≤ 60. Không được hạ ngưỡng để "cho test pass".
- Bốn chốt chặn bắt buộc: (1) brief yêu cầu 185–250 từ; (2) `validate_and_save_script` từ chối kịch bản ngoài cửa sổ;
  (3) `video_editor` tự kéo dài tới ≥ 61.5s rồi `ffprobe` gate; (4) `tiktok_uploader` từ chối file < 61s.
- Test hồi quy: `tests/regression/test_regression_duration_rule.py` phải luôn xanh.

## 0b. Đồng bộ repo TRƯỚC KHI làm việc (bắt buộc)
- Mở đầu mỗi phiên/task: `git fetch --all --prune` rồi `git pull --ff-only` trên nhánh đang làm (và kiểm tra `git status` sạch).
- Nếu nhánh có commit mới từ máy khác (ví dụ ảnh/hậu kỳ sinh trên máy local), phải pull về trước khi sửa code để tránh xung đột.
- Nếu `pull --ff-only` thất bại: dừng lại, `git fetch` + `git merge --no-edit origin/<nhánh>` rồi chạy lại toàn bộ CI gate; không force-push.
- Trước khi push: fetch lại một lần nữa, đảm bảo không bị lệch với remote.

## 1. BẮT BUỘC dùng container dev `vcu-studio-dev` trong suốt quá trình phát triển
- Mọi lệnh cài đặt, test, lint, typecheck, chạy `vcu`, render, MCP server **phải** chạy trong container Podman
  `vcu-studio-dev` (image `vcu-studio:latest`, `Containerfile`). Cổng vào duy nhất: `scripts/vcu-container.sh`.
- **Cấm** `pip install`, `pytest`, `ruff`, `mypy`, `python -m vcu_studio`, `vcu ...` trực tiếp trên host hoặc trong
  sandbox `ai-agents`. Không tạo venv trên host. Không cài GPU lib lên host.
- Đầu mỗi phiên (sau bước 0b): `scripts/vcu-container.sh up` (tự build image nếu chưa có).
- **Kiểm tra trước & ưu tiên `podman-mnt`:** Luôn chạy `podman-mnt ps` (`-a`) và `podman ps` (`-a`) trước để kiểm tra
  container đã được build/tồn tại chưa — nếu đã có thì tái sử dụng môi trường đang có, **không build lại**. Luôn ưu tiên
  dùng `podman-mnt` (lưu dữ liệu container trên ổ mount `/mnt/nvme1n1p1`).
- Đổi dependency → sửa `pyproject.toml` (nguồn duy nhất), rồi `scripts/vcu-container.sh rm && scripts/vcu-container.sh build && scripts/vcu-container.sh up`.
  Không `pip install` tay trong container để "chữa cháy" — sẽ mất khi tạo lại container.
- Báo cáo kết quả test/CI chỉ hợp lệ khi chạy trong container. Nếu container không lên được: dừng lại và báo người dùng,
  không lùi về chạy trên host.
- Ngoại lệ duy nhất: phiên cloud không có Podman — `VCU_ALLOW_HOST=1 VCU_PY_BIN=/opt/vcu-venv/bin scripts/ci_local.sh`.
- Chi tiết: `skills/engineering/container-env/SKILL.md`.

## 2. Strict TDD (Red → Green → Refactor)
Viết test trong `tests/` trước, xác nhận RED, rồi mới viết `src/vcu_studio/`. Mỗi commit:
`pytest` (100% line + branch), `ruff check`, `ruff format --check`, `mypy --strict`.
Adapter phần cứng/ngoài (CUDA, FFmpeg, Playwright, RSS, ComfyUI) đi qua Protocol + DI. Chỉ `# pragma: no cover` cho `__main__` và `TYPE_CHECKING`.

## 3. Skills tiến hóa
Đọc `skills/` trước mỗi task; cập nhật `## Evolution Log & Pitfalls` trong cùng commit khi gặp bài học mới.

## 4. Git & Mô hình 3 nhánh (`main` / `dev` / `stories`)
- `main`: bản phát hành gắn tag `vX.Y.Z` (mã nguồn, container, assets gốc, docs) — cấm commit trực tiếp, đóng băng sau release.
- `dev`: nhánh tích hợp tính năng/sửa lỗi công cụ; chỉ merge vào `main` khi release. Conventional Commits.
- `stories`: **orphan branch độc lập** lưu lịch sử câu chuyện từng mùa (`stories/season_XX/`, `data/universe_state.json`, `skills/vcu-director/SKILL.md`). Khi làm Season 2–3 bằng Studio container cài từ `main`, checkout nhánh `stories` vào thư mục làm việc (`--output`) và chỉ commit/push độc lập trên `stories`.

## 4b. Flow MCP Hands-On cho Agent sản xuất tập mới (Season 2–3)
1. Đọc resources: `vcu://bible/characters`, `vcu://bible/locations`, `vcu://state/lore`, `vcu://config/current`.
2. `fetch_vn_trending_news` → `analyze_news_for_satire` → `plan_episode_story` → `get_dialogue_guide`.
3. **Nguồn kịch bản chuẩn là nhánh `stories`** (`stories/season_XX/ep_NNN.json`); `output/ep_NNN/script.json` chỉ là sản phẩm dựng. Trước mỗi tập: `git fetch`, lấy JSON từ `origin/stories`, ghi commit, đồng bộ thoại/nhân vật/địa điểm/hành động, chỉ thêm `shot` và `wardrobe_overrides`; dùng lại ảnh storyboard/clip của shot không đổi.
   Viết `EpisodeScript` (61–90s, ~190–220 từ, tối đa 4 nhân vật/cảnh; phong cách **hài hước + trào phúng trực diện kiểu *Số Đỏ / Chí Phèo***, ăn ngay không ẩn ý vòng vo; đủ `sources`, `fact_basis`, `reactions`, **mỗi câu thoại và `beat` có `shot`**: phim cốt truyện 3D, hành động khớp hoàn cảnh, chuyển cảnh theo nội dung (cùng hoặc khác địa điểm), không ép số lần; trả setup cũ & cài `new_setup`).
   **Âm thanh:** không tiếng môi trường (chim, gió, sông). Chỉ viết tiếng động vào `action`/`beat` khi hành động đó thật sự cần nghe (đập bàn, ghế gãy, điện thoại rung, xe máy, rót trà, hàn, báo tiền về); tối đa 3 tiếng một tập.
4. `review_script_craft` (≥ 70) → `save_and_validate_script` → `vcu storyboard` (**xem và duyệt contact sheet trước khi tốn GPU**; shot sai thì sửa `staging`, tăng `take`) → `produce_episode_video` + `get_job_status` (không chạy 2 job GPU cùng lúc). Trong lúc render và sau khi xong chạy `vcu qc --out-dir <thư mục tập>`; chỉ mở dải khung của clip bị gắn cờ, rồi xem lướt cả video trước khi phát hành.
5. `commit_episode_lore` (từ chối ≤ 60s) → `upload_to_tiktok` (mặc định `private`, luôn có `--dry-run`, bật nhãn AI) → commit tiến độ lên nhánh `stories`.

### Quy ước sửa nhánh `stories` (ai viết/sửa kịch bản: người, Gemini, Antigravity)
Trước khi đẩy lên `origin/stories` phải chạy `scripts/vcu-container.sh exec vcu factory preflight --from <tập đầu> --count <số tập>` (hoặc công cụ MCP `factory_preflight`) và sửa hết `errors`. Nhà máy cũng tự kiểm tra 40 tập tới và **giữ** tập lỗi gần tới lượt trước khi tốn GPU. `action` cũ lệch sau khi viết lại thoại sẽ bị thay bằng hành động mặc định an toàn (cảnh báo `ACTION_REPLACED`): nên viết lại `action` cho khớp thoại mới.

## 5. Vũ trụ Vườn Cừa
Kênh TikTok: **Anh em Vườn Cừa**. Mỗi tập độc lập nhưng phải: trả 1 `open_setup` cũ, cài 1 setup mới ở Post-Credit,
nhắc ≥1 Easter Egg (sổ nợ/sự kiện cũ). Tập 12/24/36 là crossover đủ 10 nhân vật.

## 6. An toàn TikTok
Mặc định `private`; `public` chỉ khi cờ tường minh; luôn có `--dry-run`; bật nhãn AI-generated.

## 7. Lệnh thường dùng (đều chạy trong container `vcu-studio`)
- Quản lý container: `scripts/vcu-container.sh build|up|status|logs|down|rm`; vào shell: `scripts/vcu-container.sh shell`.
- Chạy lệnh bất kỳ: `scripts/vcu-container.sh exec <cmd...>` (vd. `scripts/vcu-container.sh exec vcu doctor`).
- Toàn bộ CI gate: `scripts/vcu-container.sh ci` (= `scripts/ci_local.sh`, tự chuyển vào container nếu gọi từ host):
  ruff check → ruff format --check → mypy → pytest unit/integration/regression.
- Một test: `scripts/vcu-container.sh test tests/unit/test_duration_policy.py::test_x --no-cov` — `addopts` trong
  `pyproject.toml` ép `--cov-fail-under=100`, nên chạy lẻ mà không có `--no-cov` sẽ fail vì coverage.
- RAM: `engines/comfy_memory.py` nhả model (`/free`) rồi, nếu chưa đủ, khởi động lại ComfyUI cục bộ giữa hai đồ thị khi nó giữ > 12 GB (hoặc máy < 4 GB trống); đừng tự giữ một server ComfyUI chạy nhiều ngày.
- Poster mùa (intro kiểu GTA): `vcu poster --season season_NN [--copy-to <Drive>]` đọc `data/posters/season_NN.json`, ra `output/posters/season_NN/`; chạy khi GPU rảnh, 3-4 poster mỗi mùa.
- Render nhiều tập: `vcu farm <ep_NNN...> --mode gpu|colab|parallel` (`--plan` để kiểm tra trước). Colab tốn đơn vị tính toán thật: không tự chạy `--mode colab|parallel` khi người dùng chưa yêu cầu.
- **Nhà máy phim (tự động):** `vcu factory run|status|pause|resume|approve|release|hold` (`src/vcu_studio/factory/`): hai làn (GPU máy + một phiên Colab giữ lâu `VCU_COLAB_KEEP`), cổng chất lượng, giao Drive + ghi lore theo thứ tự tập; dashboard `/factory` trên `vcu web`; tự khởi động bằng `scripts/factory-up.sh` hoặc `scripts/vcu-factory.service`. Colab chỉ mở được khi người dùng đã bật nhà máy (nó tốn đơn vị thật). Công cụ nhận phiên mở từ web: `scripts/colab-adopt.sh`; theo dõi log VM: `scripts/colab-tail.sh`.
- CLI `vcu` (`src/vcu_studio/cli.py`): `vcu doctor`, `vcu script brief|validate`, `vcu render --script <file> [--dry-run]`,
  `vcu stage tts|lipsync|edit --script <file>`, `vcu lore commit`, `vcu tiktok upload`.
- Studio (sản xuất): `scripts/vcu-container.sh studio build --output <dir>`, rồi `studio claude|agy|codex`. MCP và agent
  chạy trong container `vcu-studio`; container dev là `vcu-studio-dev`.
- Chọn kho lưu: `scripts/vcu-container.sh --podman|--podman-mnt <lệnh>`; không ghi thì ưu tiên `podman-mnt` nếu có.
- WebGUI: `scripts/vcu-container.sh web` → `http://127.0.0.1:8765`. Tài liệu: `docs/architecture.md`, `docs/user-guide.md`
  (nguồn; sửa xong chạy `scripts/vcu-container.sh exec python scripts/docs_html.py` rồi `vcu docs check`).
- Release: `scripts/release.sh`.

## 8. Kiến trúc (bức tranh lớn)
- **Một lớp điều phối duy nhất**: `service.StudioService` chứa mọi nghiệp vụ; `mcp_server.py` (FastMCP) và `cli.py`
  chỉ là vỏ mỏng gọi vào nó. Mỗi method công khai bọc bởi `@safe` → không bao giờ raise, luôn trả
  `{"ok": bool, ..., "code": ...}`; mã lỗi máy đọc được (vd. `DURATION_TOO_SHORT`) lấy từ thuộc tính `code` của exception.
- **Luồng một tập** (khớp các MCP tool và `/vcu-episode` ở `.claude/commands/`): `news_scraper` → `script_builder`
  (brief + validate, đọc lore) → `engines/pipeline.Pipeline` (stage `tts` → `lipsync` → `edit`: whisper align +
  encode + 61s gate) → `LoreManager.commit_episode` → `tiktok_uploader`. Render chạy nền qua `core/job_manager`
  (SQLite `data/jobs.db`), theo dõi bằng `get_job_status`.
- **DI cho phần cứng**: `pipeline.make_deps` chọn backend thật hay fake theo `dry_run` (TTS, lipsync, Whisper aligner,
  `VramGuard` với `NvmlProbe`/`NullProbe`). Lệnh ngoài đi qua Protocol `core/runner.Runner` để test fake được.
  Model/tool GPU bên thứ ba nằm ở `/opt/third_party`.
- **Dữ liệu & state**: gốc dự án = `$VCU_HOME` hoặc CWD (`config.project_root`). `config.yaml` → `StudioConfig`.
  `data/world_bible.json` sinh từ `proposal-vu-tru-xom-lang.html` (nguồn canon gốc, qua `core/html_parser`);
  `data/universe_state.json` là state tiến triển theo tập (open setups, sổ nợ, phase); `universe_state.seed.json` để reset.
  Ghi file dùng `core/atomic`. Test dùng fixture `root` để trỏ `VCU_HOME` vào `tmp_path`.
- **MCP**: `vcu mcp` (stdio) do agent trong studio khởi chạy (`Containerfile.studio`, `installer.py`). Ngoại lệ có kiểm soát: nhà máy
  phim mở `http://127.0.0.1:8765/mcp` (streamable HTTP) trên dashboard, bắt buộc Bearer token (`data/mcp_token`, 0600), chỉ có công cụ
  sản xuất (`factory/mcp_tools.py`), không đăng TikTok/khóa nhân vật/sửa stories, mọi thao tác ghi audit. Không cấu hình agent trên host
  hay trong sandbox dev.
- Spec gốc: `docs/spec_v3_3.md` (ghi 45–60s đã lỗi thời — luật >60s ở mục 0 thắng; container `devapp` trong spec
  nay là `vcu-studio`, `setup_devapp.sh`/`devapp-exec.sh` đã thay bằng `scripts/vcu-container.sh`).
- `.claude/skills` là symlink tới `skills/`; skill `vcu-director` dùng khi viết kịch bản.

## 9. Phong cách hình ảnh
Nhân vật: thú nhân hoá dựng 3D kiểu phim hoạt hình; bối cảnh: làng Hương Trà (Vườn Cừa, Tam Kỳ) như ảnh chụp thật —
sưa/đa cổ thụ, nhà cấp 4 ngói đỏ tường vôi, bờ sông Tam Kỳ. Tham khảo `assets/references/style/` (phong cách) và
`assets/references/huong_tra/` (bối cảnh thật, có README mô tả). Ảnh tham khảo là của bên thứ ba: không commit,
không đưa vào video, không img2img. Ảnh sinh bằng ComfyUI + FLUX trong container
(`scripts/vcu-container.sh models` → `comfyui` → `exec vcu assets generate --backend comfyui --overwrite`).
**Nhân vật fix cứng kiểu studio 3D** (`engines/character_model.py`): mỗi nhân vật có đúng 1 master
(`assets/characters/<id>/model/master.png`, chính diện, nền xám). Quy trình: `--only masters` → người dùng duyệt →
`vcu assets lock <id>` (sha256 vào `data/character_locks.json`) → `--only model` sinh bộ "diễn viên AI" 24 ảnh bằng
FLUX Kontext *từ master* (`scripts/vcu-container.sh models kontext`): 5 góc toàn thân, 9 biểu cảm, 5 góc cận mặt,
4 khẩu hình miệng (lip-sync) + hero; tự ghép `<id>_sheet|_expressions|_faces.png` và `model/manifest.json`.
Master đã khóa không bao giờ bị sinh lại (kể cả `--overwrite`); ảnh dẫn xuất của nhân vật chưa khóa bị `blocked`;
master bị sửa sau khi khóa → lỗi. Agent **không tự lock/unlock** — chỉ khi người dùng duyệt. Video chỉ dựng từ bộ ảnh đã khóa.
Mỗi tập cần keyframe nhân vật đúng bối cảnh (cũng sinh từ master): `vcu assets generate --only keyframes --location <loc> --id <char>`.
Mỗi bối cảnh có bộ góc máy (`--only angles`, `engines/scene_angles.py`) dẫn xuất từ ảnh bối cảnh gốc,
lưu ở `assets/scenes/<id>/<angle>.png`.
**Luồng dựng phim chính thức (phim cốt truyện 3D, `engines/storyboard.py` + `engines/talk_video.py`):** mỗi shot có ảnh
mở đầu riêng, `Qwen-Image-Edit 2511` ghép từ master đã khóa + ảnh bối cảnh/góc máy (tối đa 3 ảnh tham chiếu mỗi lượt,
nhân vật thứ ba ghép ở lượt hai). Không nối khung cuối sang shot khác (nguyên nhân làm nhân vật trôi hình). Cảnh một
người nói dùng InfiniteTalk `single_speaker`; shot không có người nói trong khung dùng Wan I2V. Kịch bản không có `shot`
vẫn chạy luồng khung nhóm cũ (Phantom-Wan), không dùng cho tập mới.
Mùa (`config.season`, mặc định `auto` theo tháng) đổi cả prompt lẫn grade hậu kỳ `huong_tra_<season>`.
