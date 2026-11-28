# MASTER SPEC & ENGINEERING PROMPT (v3.3): VCU STUDIO

> **Vũ Trụ Điện Ảnh Xóm Làng — MCP-Native Video Factory, Strict TDD, Containerized `devapp`, Sandbox MCP Release Bundle & Full Technical/User Documentation (`.md` & `.html`)**

> **Hướng dẫn khởi chạy với Claude Code (`claude`) / Antigravity (`agy`) / Codex (`codex`):**
> Đặt file này cùng file kịch bản gốc `proposal-vu-tru-xom-lang.html` vào thư mục gốc dự án trên ổ dữ liệu mount chung (ví dụ `/mnt/projects/vcu-studio/`). Mở AI Coding Agent trong thư mục đó và ra lệnh:
> *"Đọc toàn bộ `vcu-studio-spec-prompt.md` và `proposal-vu-tru-xom-lang.html`. Chuyển sang Plan Mode: trước tiên khởi tạo container môi trường `devapp` và cài đặt toàn bộ dependencies bên trong `devapp`, khởi tạo Git repo (`main` & `dev`), tạo file `AGENT.md` và thư mục `skills/`. Tuân thủ tuyệt đối quy trình TDD (viết toàn bộ bộ test trước rồi mới viết source code), thực thi mọi lệnh test/build/run trong `devapp`, đạt 100% pass & 100% coverage, xuất đầy đủ bộ tài liệu kiến trúc kỹ thuật và hướng dẫn sử dụng `.md` + `.html`, và cập nhật liên tục `skills/` sau mỗi Phase."*

## 1. Mục tiêu & Luồng Vận hành Khép kín (End-to-End Flow)

Xây dựng **VCU Studio (`vcu-studio`)** — framework sản xuất video ngắn TikTok (9:16, 45–60s) chạy **100% Local Zero-Cost** trên PC cá nhân có GPU NVIDIA (**RTX 3060 12GB VRAM, 32GB RAM, Fedora Linux KDE**) với toàn bộ runtime, dependencies và thực thi code được cô lập hoàn toàn trong container riêng biệt tên **`devapp`**, và đóng gói dưới dạng **MCP Server Installer Bundle** để cài đặt gọn nhẹ vào các container sandbox chứa AI CLI như **`ai-agents`**.

Hệ thống kết hợp **Lớp Xây Dựng Kịch Bản (Script Builder Layer)** đóng gói trực tiếp trong **MCP Server** và **Claude Code / Antigravity Skill & Slash Command**. Người dùng chỉ cần mở `claude-cli` hoặc `agy-cli` (từ bên trong container `ai-agents`) gõ 1 lệnh duy nhất:

```bash
/vcu-episode --topic "giá vàng" --publish
# hoặc chạy hoàn toàn tự động theo tin nóng tuần này:
/vcu-episode --auto
```

Toàn bộ luồng điều phối tự động chạy khép kín giữa container sandbox `ai-agents` và container thực thi GPU `devapp`:

```text
[Sandbox `ai-agents`: Người dùng gõ /vcu-episode trong claude-cli / agy-cli / codex]
                       │
                       ▼ (MCP Bridge: SSE HTTP hoặc Podman Exec Shim)
┌────────────────────────────────────────────────────────────────────────────┐
│  BƯỚC 1: SĂN TIN & CHUẨN BỊ BRIEF (MCP Script Builder Layer -> `devapp`)   │
│  Agent gọi MCP: fetch_vn_trending_news() + prepare_script_brief()          │
│  -> Trả về: Tin nóng VN + World Bible + Lịch sử tập + Sổ nợ + Gợi ý Scene  │
└──────────────────────┬─────────────────────────────────────────────────────┘
                       │
                       ▼
┌────────────────────────────────────────────────────────────────────────────┐
│  BƯỚC 2: BIÊN KỊCH & KIỂM ĐỊNH (AI Showrunner + MCP Validator)             │
│  Agent viết kịch bản 4 lớp (Hook - Tung hứng/Easter Egg - Twist - Credit)  │
│  Agent gọi MCP: save_and_validate_script(script_json)                      │
│  -> Kiểm tra schema, thời lượng thoại (45-60s), tồn tại scene/crop box     │
│  -> Lưu file `output/ep_XXX/script.json`                                   │
└──────────────────────┬─────────────────────────────────────────────────────┘
                       │ (Dừng duyệt kịch bản hoặc đi thẳng nếu --auto)
                       ▼
┌────────────────────────────────────────────────────────────────────────────┐
│  BƯỚC 3: SẢN XUẤT VIDEO LOCAL GPU (Trong container `devapp` + RTX 3060)    │
│  Agent gọi MCP: produce_episode_video(script_path)                         │
│  -> F5-TTS-Vi -> LivePortrait/EchoMimic -> faster-whisper -> FFmpeg NVENC  │
│  -> Xuất `output/ep_XXX/ep_XXX_final.mp4` (1080x1920, -14 LUFS, hardsub)   │
└──────────────────────┬─────────────────────────────────────────────────────┘
                       │
                       ▼
┌────────────────────────────────────────────────────────────────────────────┐
│  BƯỚC 4: CẬP NHẬT VŨ TRỤ & ĐĂNG TIKTOK (MCP Lore & Publisher)              │
│  Agent gọi MCP: commit_episode_lore() -> Cập nhật `universe_state.json`    │
│  Agent gọi MCP: upload_to_tiktok()    -> Đẩy video qua `tiktok-uploader`   │
└────────────────────────────────────────────────────────────────────────────┘
```

## 2. Kiến trúc Môi trường Cô lập: Container `devapp` & Sandbox `ai-agents`

Toàn bộ việc cài đặt gói Python nặng, PyTorch CUDA, FFmpeg NVENC, Playwright/Chromium, chạy `pytest`, và thực thi render video **bắt buộc diễn ra bên trong container `devapp`** — tách biệt hoàn toàn với hệ điều hành host Fedora KDE và tách biệt với container sandbox **`ai-agents`** (nơi chạy `claude`, `agy`, `codex`).

### 2.1. Đặc tả Hạ tầng Container (`Containerfile` & `scripts/setup_devapp.sh`)

AI Agent phải tạo sẵn `Containerfile` và script tự động dựng/cài đặt môi trường `scripts/setup_devapp.sh`:

* **Base Image:** `docker.io/nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04` (tương thích driver NVIDIA trên Fedora KDE).
* **Runtime Engine:** Rootless **Podman** (hoặc **Toolbx**) với NVIDIA Container Toolkit (CDI `--device nvidia.com/gpu=all`), `--security-opt=label=disable` (tránh xung đột SELinux trên Fedora), và `--shm-size=8g` (đủ shared memory cho PyTorch/Playwright).
* **Mount Dữ liệu Chung:** Thư mục dự án trên ổ `/mnt` (ví dụ `/mnt/projects/vcu-studio`) được mount vào `/workspace/vcu-studio` bên trong `devapp` để cả sandbox `ai-agents` và runtime `devapp` dùng chung mã nguồn, assets và output.
* **Thành phần Cài đặt Bên trong `devapp`:**
  1. Hệ thống: `python3.11`, `python3.11-venv`, `uv`, `git`, `ffmpeg` (hỗ trợ `h264_nvenc`), `libgl1`, `libglib2.0-0`, fonts tiếng Việt (`fonts-noto`, `Montserrat ExtraBold`).
  2. Môi trường ảo `/opt/vcu-venv` (nằm trong lớp container để đạt tốc độ I/O tối đa):
     * Core & Web & MCP: `mcp[cli]`, `typer`, `rich`, `pydantic>=2.0`, `pyyaml`, `beautifulsoup4`, `feedparser`, `duckduckgo-search`, `fastapi`, `uvicorn[standard]`, `jinja2`, `python-multipart`, `websockets`, `aiosqlite`.
     * Quality & Testing: `pytest`, `pytest-cov`, `pytest-asyncio`, `httpx`, `ruff`, `mypy`.
     * Local AI & Media: `torch` (CUDA 12.4), `torchaudio`, `edge-tts`, `faster-whisper`, `pillow`, `pynvml`, `playwright` + `chromium` (`playwright install chromium --with-deps`), `tiktok-uploader`, cùng bộ cài đặt `F5-TTS-Vietnamese` và `LivePortrait` / `EchoMimic` vào `/opt/third_party/`.

### 2.2. Kết nối MCP Server từ Container Sandbox `ai-agents` sang `devapp`

Vì `ai-agents` là một container sandbox độc lập, MCP Server phải hỗ trợ **2 chế độ kết nối linh hoạt** cho bộ cài sandbox:

1. **Chế độ Bridge qua HTTP SSE (`--transport sse`, Khuyên dùng cho Sandbox):** `devapp` chạy nền dịch vụ `vcu mcp --transport sse --host 127.0.0.1 --port 8766` (cùng network namespace hoặc localhost forwarding). Trong container `ai-agents`, bộ cài MCP chỉ cần cấu hình endpoint `http://127.0.0.1:8766/sse` — **không cần cài bất kỳ thư viện GPU nặng nào vào `ai-agents`**.
2. **Chế độ Standalone / Local Stdio (`vcu-mcp-client`):** Bộ cài wheel nhẹ (`vcu-studio` bản core không kèm `[gpu]`) cài trực tiếp vào `ai-agents`, chạy `vcu mcp` qua `stdio` (hỗ trợ chế độ `dry-run` hoặc ủy quyền job qua `jobs.db` / API của `devapp`).

## 3. Quy trình Phát triển Phần mềm Bắt buộc (SDLC, AGENT.md & Skills)

> **Cảnh báo cho AI Agent:** Toàn bộ quy định trong Mục 3 là **ràng buộc cứng (Hard Constraints)**. Không được bỏ qua bất kỳ bước nào.

### 3.1. File Quy tắc Trung tâm: `AGENT.md` (Bắt buộc tạo ở Phase 0)

Ngay khi bắt đầu dự án, Agent phải tạo file `AGENT.md` (và đồng bộ/symlink sang `CLAUDE.md`) ở thư mục gốc repo. `AGENT.md` định nghĩa các luật bất di bất dịch:

1. **Thực thi Cô lập trong `devapp`:**
   * **Cấm tuyệt đối** cài đặt gói Python, model AI, Playwright hay chạy `pytest`/`vcu` trực tiếp trên máy host. Mọi lệnh cài đặt, chạy test, lint, typecheck và dựng phim **bắt buộc thực thi bên trong container `devapp`**.
2. **Test-First (Strict TDD — Red $\rightarrow$ Green $\rightarrow$ Refactor):**
   * **Cấm tuyệt đối** viết source code trong `src/vcu_studio/` trước khi viết đầy đủ bộ test tương ứng trong `tests/`.
   * Trình tự bắt buộc cho mọi tính năng/module:
     1. Viết test case (unit + integration + regression + edge cases) trước.
     2. Chạy `pytest` trong `devapp` xác nhận trạng thái **RED** (fail đúng lý do chưa có implementation).
     3. Viết code tối thiểu sạch sẽ trong `src/` để chuyển sang **GREEN** (pass 100%).
     4. Refactor code + kiểm tra `ruff` (lint/format) + `mypy` (strict typing) + kiểm tra **100% coverage** bên trong `devapp`.
3. **Tiêu chuẩn Regression & Coverage 100%:**
   * Toàn bộ bộ test regression (`tests/regression/` + `tests/unit/` + `tests/integration/`) phải đạt **100% PASS** và **100% LINE & BRANCH COVERAGE** trên `src/vcu_studio/`.
   * Lệnh kiểm chuẩn bắt buộc chạy trong `devapp` trước mỗi commit:
     ```bash
     podman exec devapp /opt/vcu-venv/bin/pytest \
       --cov=vcu_studio --cov-branch --cov-report=term-missing --cov-fail-under=100
     ```
   * Mọi adapter tương tác phần cứng hoặc bên ngoài (`CUDA/PyTorch`, `FFmpeg`, `Playwright`, `RSS/DuckDuckGo`) **phải** được thiết kế qua **Protocol / Dependency Injection**, tách lớp runner mỏng có thể mock/fake sạch sẽ. Không lạm dụng `# pragma: no cover` (chỉ được phép cho `if __name__ == "__main__":` và `if TYPE_CHECKING:`).
4. **Kỷ luật Cập nhật `skills/` Liên tục (Continuous Skill Evolution):**
   * Trước khi bắt đầu mỗi Phase/Task, Agent **bắt buộc** đọc các file liên quan trong thư mục `skills/`.
   * Trong quá trình phát triển, mỗi khi phát hiện lỗi thư viện trong container `devapp`, cấu hình CUDA/CDI, mẹo tối ưu VRAM, mẫu thiết kế mới, cấu trúc DOM TikTok, hoặc edge case regression mới $\rightarrow$ Agent **phải cập nhật ngay** vào file skill tương ứng trong `skills/` (kèm mục `## Evolution Log & Pitfalls`) ngay trong cùng commit đó.
5. **Quy tắc Quản lý Git (2 Nhánh: `dev` và `main`):**
   * **`main`:** Nhánh production ổn định, chỉ chứa các bản release đã gắn tag `vX.Y.Z`. **Cấm commit trực tiếp lên `main`.**
   * **`dev`:** Nhánh tích hợp phát triển chính. Toàn bộ quá trình code từng Phase thực hiện trên nhánh `dev` (hoặc tách nhánh tạm ngắn hạn `feat/<ten>` từ `dev` rồi merge lại vào `dev`).
   * Sử dụng **Conventional Commits**: `test(...)`, `feat(...)`, `fix(...)`, `refactor(...)`, `docs(skills): ...`, `docs(arch): ...`, `ci(...)`, `chore(release): ...`.

### 3.2. Thư mục `skills/` (Bộ Kỹ năng Phát triển & Vận hành Tự cập nhật)

Tạo thư mục `skills/` ở gốc repo (và liên kết vào `.claude/skills/`):

1. **Nhóm Kỹ năng Xây dựng Phần mềm (`skills/engineering/`):**
   * `skills/engineering/container-devapp-env/SKILL.md`
   * `skills/engineering/tdd-and-regression/SKILL.md`
   * `skills/engineering/mcp-and-cli-architecture/SKILL.md`
   * `skills/engineering/local-gpu-pipeline/SKILL.md`
   * `skills/engineering/webgui-htmx-fastapi/SKILL.md`
   * `skills/engineering/git-cicd-release/SKILL.md`
2. **Nhóm Kỹ năng Đạo diễn Nội dung (`skills/director/`):**
   * `skills/director/vcu-director/SKILL.md`

## 4. Đặc tả Bộ Tài liệu Kỹ thuật Kiến trúc & Hướng dẫn Sử dụng (`.md` & `.html`)

AI Agent bắt buộc xây dựng và duy trì **2 bộ tài liệu chính thức** đặt trong thư mục `docs/` (và tích hợp nút mở trực tiếp trên thanh điều hướng của WebGUI Dashboard cũng như đóng gói kèm trong `vcu-mcp-bundle-vX.Y.Z.tar.gz`). Cả hai bộ tài liệu đều phải xuất đồng bộ dưới **2 định dạng song song: Markdown (`.md`) và HTML độc lập giao diện đẹp, tự chứa CSS/SVG diagram (`.html`)**.

### 4.1. Bộ Tài liệu 1: Kiến trúc Kỹ thuật Dự án Chi tiết (`docs/architecture.md` & `docs/architecture.html`)

Phải trình bày sâu ở mức **System & Software Architecture**, bao gồm sơ đồ kiến trúc (Mermaid trong `.md` và SVG/HTML diagram sắc nét trong `.html`), luồng dữ liệu, contract dữ liệu và cơ chế vận hành nội bộ:

1. **Tổng quan Kiến trúc Hệ thống & Phân tách Hạ tầng (`Host Fedora KDE` vs `devapp GPU Container` vs `ai-agents Sandbox`):**
   * Sơ đồ topology mạng, volume mount `/mnt/projects/vcu-studio` $\leftrightarrow$ `/workspace/vcu-studio`, passthrough GPU NVIDIA CDI, cơ chế chia sẻ IPC/SSE port `8766` và WebGUI port `8765`.
2. **Kiến trúc Nội bộ 5 Tầng & Dependency Injection:**
   * Sơ đồ phụ thuộc module (`cli` / `mcp_server` / `web` $\rightarrow$ `engines` $\rightarrow$ `core` $\rightarrow$ `adapters`), giải thích mô hình Protocol/Interface giúp tách biệt logic nghiệp vụ khỏi runtime CUDA/FFmpeg/Playwright để đạt 100% test coverage.
3. **Thiết kế MCP Server (`FastMCP`) & Giao thức Tương tác AI Agent:**
   * Bảng đặc tả chi tiết toàn bộ 5 Resources, 1 Prompt và 8 Tools (tham số đầu vào, kiểu trả về JSON, mã lỗi, cơ chế chạy `stdio` vs `sse`).
4. **Cơ chế Quản lý Bộ nhớ Dài hạn (Lore Engine) & Data Schemas:**
   * Cấu trúc dữ liệu chi tiết của `world_bible.json`, `universe_state.json`, `EpisodeScript`, `DirectorBrief`, cơ chế Atomic Write (`os.replace` + backup rotation) và lược đồ bảng SQLite `jobs.db`.
5. **Kiến trúc Pipeline Xử lý Đa phương tiện & Quản lý VRAM 12GB (`vram_guard`):**
   * Sơ đồ tuần tự giải phóng VRAM qua 4 stage (`F5-TTS-Vi` $\rightarrow$ `LivePortrait/EchoMimic` $\rightarrow$ `faster-whisper fp16` $\rightarrow$ `FFmpeg h264_nvenc`), thuật toán tính toán tọa độ `character_crops`, Ken Burns zoom, cấu trúc file phụ đề `.ass` và biểu đồ FFmpeg `filter_complex` trộn 3 lớp âm thanh chuẩn `-14 LUFS`.
6. **Kiến trúc TikTok Publisher & Bảo mật Phiên đăng nhập:**
   * Cơ chế hoạt động của `tiktok-uploader` trên Playwright Chromium headless, nạp Netscape cookies, xử lý hẹn lịch, gắn nhãn nội dung AI và cơ chế chụp ảnh chẩn đoán Captcha.
7. **Kiến trúc WebGUI Dashboard (`FastAPI + HTMX + WebSocket`):**
   * Luồng cập nhật trạng thái job bất đồng bộ qua SQLite + WebSocket log streaming và giám sát GPU `pynvml`.

### 4.2. Bộ Tài liệu 2: Hướng dẫn Sử dụng Toàn diện với `claude-cli` & `agy-cli` (`docs/user-guide.md` & `docs/user-guide.html`)

Phải được viết theo dạng **Cẩm nang Thực hành Từng bước (End-to-End Playbook)** từ lúc chưa có gì cho đến khi tự động xuất bản video hàng tuần, bao gồm các tab/mục riêng biệt cho cả **`claude-cli` (Claude Code)** và **`agy-cli` (Google Antigravity)**:

1. **Công đoạn 1: Khởi tạo Hạ tầng & Cài đặt MCP Bundle vào Sandbox (`ai-agents`):**
   * Bước 1.1: Chạy `scripts/setup_devapp.sh` khởi tạo container GPU `devapp` và bật dịch vụ nền MCP SSE (`:8766`) + WebGUI (`:8765`).
   * Bước 1.2: Cài đặt `vcu-mcp-bundle-vX.Y.Z.tar.gz` vào container `ai-agents` (`./install-mcp-sandbox.sh --mode sse --url http://127.0.0.1:8766/sse`).
   * Bước 1.3: Kiểm tra kết nối bằng `vcu mcp-doctor` và xác minh nhận diện MCP trong cả `claude-cli` (`/mcp`) lẫn `agy-cli`.
2. **Công đoạn 2: Nạp World Bible & Chuẩn bị Tài nguyên Nhân vật / Bối cảnh (Assets):**
   * Chạy `vcu init --from-html proposal-vu-tru-xom-lang.html`.
   * Hướng dẫn chuẩn bị ảnh gốc 10 nhân vật, ảnh Master Scene 9:16, khai báo tọa độ `character_crops`, thu âm/chuẩn bị 10 file giọng mẫu `.wav` (5–10 giây) cho F5-TTS và kiểm tra bằng `vcu assets check`.
3. **Công đoạn 3: Cấu hình Hệ thống & Kết nối Tài khoản TikTok Kênh Phụ:**
   * Hướng dẫn xuất file `tiktok_cookies.txt` (Netscape format), kiểm tra bằng `vcu tiktok auth-check`, cấu hình `config.yaml` (chọn `f5_tts`/`edge_tts`, `liveportrait`/`static_zoom`, chế độ đăng `private`/`public`).
4. **Công đoạn 4: Vận hành Sản xuất Video Full Công đoạn bằng `claude-cli` (Claude Code):**
   * Cách gọi slash command `/vcu-episode` với đầy đủ các biến thể thực tế:
     * Chế độ tương tác duyệt kịch bản từng bước (`/vcu-episode`).
     * Chế độ chỉ định chủ đề thời sự, nhân vật & địa điểm cụ thể (`/vcu-episode --topic "..." --chars "..."`).
     * Chế độ chạy thử nghiệm nhanh không tốn GPU (`/vcu-episode --dry-run`).
     * Chế độ tự động hoàn toàn từ săn tin đến đăng TikTok (`/vcu-episode --auto --publish`).
   * Mẫu hội thoại thực tế với Claude Code khi muốn chỉnh sửa lời thoại, đổi cú twist hoặc cập nhật sổ nợ Bà Tám trước khi bấm render.
5. **Công đoạn 5: Vận hành Sản xuất Video Full Công đoạn bằng `agy-cli` (Google Antigravity):**
   * Cách cấu hình và kích hoạt skill `vcu-director` trong `agy-cli`.
   * Bộ câu lệnh prompt chuẩn để điều phối `agy-cli` gọi tuần tự các MCP tools (`fetch_vn_trending_news` $\rightarrow$ `prepare_script_brief` $\rightarrow$ `save_and_validate_script` $\rightarrow$ `produce_episode_video` $\rightarrow$ `commit_episode_lore` $\rightarrow$ `upload_to_tiktok`).
6. **Công đoạn 6: Theo dõi, Duyệt Bài & Quản trị qua WebGUI Dashboard (`:8765`):**
   * Hướng dẫn sử dụng 5 trang trên WebGUI (`/`, `/episodes`, `/studio`, `/lore`, `/settings`, `/docs`) để theo dõi tiến trình render real-time, xem trước video, sửa hashtag và duyệt đăng công khai.
7. **Công đoạn 7: Xử lý Sự cố Thường gặp (Troubleshooting Playbook):**
   * Bảng tra cứu nhanh cách xử lý các lỗi thực tế: hết VRAM GPU, sai định dạng cookie TikTok / gặp Captcha, lệch thời lượng kịch bản (>60s), lỗi mount SELinux trong Podman, hoặc mất kết nối SSE giữa `ai-agents` và `devapp`.

## 5. Quy trình CI/CD & Release Bộ Cài MCP Server cho Sandbox (`vX.Y.Z`)

Thiết lập đầy đủ workflow tự động bằng **GitHub Actions** (`.github/workflows/`), đồng thời tích hợp script `scripts/ci_local.sh` và `scripts/build_mcp_bundle.sh` để chạy kiểm chứng ngay bên trong container `devapp`.

### 5.1. CI Pipeline (`.github/workflows/ci.yml`)

Kích hoạt tự động khi `push` hoặc `pull_request` vào `dev` và `main`:

1. **Container Build Verification:** Kiểm tra `Containerfile` build hợp lệ.
2. **Lint & Format Check:** `ruff check .` và `ruff format --check .`
3. **Static Type Check:** `mypy src/vcu_studio`
4. **Full Test & Regression Gate (Bắt buộc 100% Pass & 100% Coverage):**
   ```bash
   pytest tests/unit tests/integration tests/regression \
     --cov=vcu_studio \
     --cov-branch \
     --cov-report=xml \
     --cov-report=term-missing \
     --cov-fail-under=100
   ```
5. **Docs & MCP Sandbox Bundle Verification:** Kiểm tra đầy đủ 4 file tài liệu (`docs/architecture.md`, `docs/architecture.html`, `docs/user-guide.md`, `docs/user-guide.html`) hợp lệ và chạy `scripts/build_mcp_bundle.sh` test cài đặt thử gói MCP bundle vào môi trường ảo giả lập container `ai-agents`.

### 5.2. Release Pipeline (`.github/workflows/release.yml`) & Bộ Cài MCP Bundle

Áp dụng chuẩn **Semantic Versioning (`vX.Y.Z`)**. Mỗi bản release đóng gói file **`vcu-mcp-bundle-vX.Y.Z.tar.gz`** bao gồm:
* `vcu_studio-X.Y.Z-py3-none-any.whl` (gói core nhẹ không kèm dependency GPU).
* `install-mcp-sandbox.sh` & `uninstall-mcp-sandbox.sh` (tự động cài đặt, copy `skills/`, slash command `/vcu-episode` và cấu hình MCP SSE/Stdio cho cả `claude-cli`, `agy-cli`, và `codex`).
* `docs/` (đầy đủ 4 file `architecture.md`, `architecture.html`, `user-guide.md`, `user-guide.html` để người dùng mở tra cứu ngay trong sandbox).

## 6. Cấu trúc Thư mục Dự án

```text
vcu-studio/
├── AGENT.md                        # [BẮT BUỘC] File luật phát triển cho AI Agent
├── CLAUDE.md                       # Tham chiếu trực tiếp AGENT.md cho Claude Code
├── CHANGELOG.md                    # Nhật ký phát hành theo tag vX.Y.Z
├── Containerfile                   # Image CUDA 12.4 + Python 3.11 + FFmpeg + Playwright cho `devapp`
├── pyproject.toml                  # Dependencies (tách optional `[gpu]`), ruff, mypy, pytest-cov (100% gate)
├── config.yaml                     # Cấu hình trung tâm
├── proposal-vu-tru-xom-lang.html   # File World Bible đầu vào
├── .mcp.json                       # Tự động kết nối MCP Server trong `devapp`
├── docs/                           # [BẮT BUỘC] Bộ tài liệu kỹ thuật & hướng dẫn sử dụng đầy đủ
│   ├── architecture.md             # Tài liệu kiến trúc kỹ thuật chi tiết (Markdown + Mermaid)
│   ├── architecture.html           # Tài liệu kiến trúc kỹ thuật chi tiết (HTML standalone + SVG diagrams)
│   ├── user-guide.md               # Hướng dẫn sử dụng full công đoạn với claude-cli & agy-cli (Markdown)
│   └── user-guide.html             # Hướng dẫn sử dụng full công đoạn với claude-cli & agy-cli (HTML standalone)
├── .github/
│   └── workflows/
│       ├── ci.yml                  # Lint + Mypy + Pytest Regression (100% cov) + Docs & Bundle Test
│       └── release.yml             # Auto-release khi push tag vX.Y.Z (đính kèm vcu-mcp-bundle)
├── packaging/
│   ├── build_mcp_bundle.sh         # Đóng gói `dist/vcu-mcp-bundle-vX.Y.Z.tar.gz` (kèm `docs/`)
│   ├── install-mcp-sandbox.sh      # Script cài đặt 1 chạm vào `ai-agents` (claude-cli/agy-cli/codex + skills)
│   ├── uninstall-mcp-sandbox.sh    # Script gỡ cài đặt khỏi sandbox
│   └── README-SANDBOX.md           # Hướng dẫn cài đặt nhanh trong container sandbox
├── scripts/
│   ├── setup_devapp.sh             # Script tự động build image, tạo & cài đặt môi trường container `devapp`
│   ├── devapp-exec.sh              # Wrapper chạy lệnh bên trong container `devapp`
│   ├── ci_local.sh                 # Chạy toàn bộ CI gate bên trong `devapp`
│   └── release.sh                  # Script hỗ trợ kiểm tra, bump version & tạo tag vX.Y.Z
├── skills/                         # [BẮT BUỘC] Kho skills cập nhật liên tục (7 files)
│   ├── engineering/
│   │   ├── container-devapp-env/SKILL.md
│   │   ├── tdd-and-regression/SKILL.md
│   │   ├── mcp-and-cli-architecture/SKILL.md
│   │   ├── local-gpu-pipeline/SKILL.md
│   │   ├── webgui-htmx-fastapi/SKILL.md
│   │   └── git-cicd-release/SKILL.md
│   └── director/
│       └── vcu-director/SKILL.md
├── .claude/
│   ├── skills -> ../skills         # Liên kết để Claude Code nạp tự động
│   └── commands/
│       └── vcu-episode.md          # Slash command `/vcu-episode`
├── assets/                         # characters/, scenes/, voices/, sfx/, fonts/
├── data/                           # world_bible.json, universe_state.json, backups/, jobs.db
├── output/                         # ep_XXX/{brief.json, script.json, tmp/, ep_XXX_final.mp4}
├── src/
│   └── vcu_studio/
│       ├── __init__.py             # __version__ = "0.1.0"
│       ├── config.py
│       ├── cli.py                  # Typer + Rich CLI (`vcu` + `vcu mcp-doctor` + `vcu docs`)
│       ├── mcp_server.py           # FastMCP Server (hỗ trợ cả `stdio` và `sse`)
│       ├── core/                   # html_parser, lore_manager, job_manager, vram_guard
│       ├── engines/                # news_scraper, script_builder, tts, lipsync, shot_director, video_editor, tiktok_uploader
│       └── web/                    # FastAPI app, routes (gồm `/docs` phục vụ HTML docs), templates (HTMX/Tailwind), static
└── tests/
    ├── conftest.py                 # Fixtures chung (tmp workspace, fake GPU/FFmpeg/Playwright)
    ├── fixtures/                   # sample_ep01.json, sample_rss.xml, minimal_proposal.html
    ├── unit/                       # Unit tests cho từng module (viết TRƯỚC source code)
    ├── integration/                # Test chuỗi MCP (stdio + sse), CLI, WebGUI, Sandbox Installer, Docs Integrity
    └── regression/                 # Bộ test regression bắt buộc pass 100% trước mọi merge/release
```

## 7. Đặc tả Các Thành phần Lõi

### 7.1. Bộ trích xuất HTML (`core/html_parser.py`)
Đọc `proposal-vu-tru-xom-lang.html` bằng `beautifulsoup4`, trích xuất:
* **`data/world_bible.json`**: Đủ 10 nhân vật (tính cách, phe phái, seed prompt, voice profile), 4 tuyến xung đột, 7 địa điểm trong làng + `scenes` kèm tọa độ `character_crops` `[x1, y1, x2, y2]`, và lộ trình 3 Phase.
* **`data/universe_state.json`**: Khởi tạo từ khối `<pre class="json-block">` trong file HTML.

### 7.2. Lớp Xây Dựng Kịch Bản (`engines/script_builder.py`)
* **`build_director_brief(...)`**: Đọc `world_bible.json` + `universe_state.json` + tin nóng từ `news_scraper`, chọn cặp nhân vật có xung đột cao (tránh lặp tập trước), chọn `scene_id`, trích sẵn Easter Eggs/sổ nợ Bà Tám và quy định cấu trúc 4 lớp (*Hook 0–5s* $\rightarrow$ *Tung hứng & Easter Egg 5–40s* $\rightarrow$ *Plot Twist 40–52s* $\rightarrow$ *Post-Credit 52–60s*), độ dài **125–175 từ tiếng Việt**.
* **`validate_and_save_script(script_json)`**: Kiểm định Pydantic v2 `EpisodeScript`, xác minh tồn tại `character_id`/`location_id`/`scene_id`, ước lượng thời lượng nói tiếng Việt (`word_count / 2.9 + pause_after_sec`, yêu cầu nằm trong 30–68s), lưu vào `output/ep_XXX/script.json`.

### 7.3. MCP Server (`mcp_server.py` — `FastMCP`)
* **Transport:** Hỗ trợ đầy đủ `stdio` (local) và `sse` (`--host`, `--port 8766` để phục vụ container sandbox `ai-agents`).
* **5 Resources:** `vcu://bible/characters`, `vcu://bible/locations`, `vcu://bible/phases`, `vcu://state/lore`, `vcu://config/current`.
* **1 Prompt:** `vcu_write_satire_episode(topic, characters)` nhúng sẵn `DirectorBrief` và quy tắc viết thoại vỉa hè an toàn chính sách TikTok.
* **8 Tools:** `fetch_vn_trending_news`, `prepare_script_brief`, `save_and_validate_script`, `produce_episode_video`, `commit_episode_lore`, `upload_to_tiktok`, `get_job_status`, `update_studio_config`.

### 7.4. CLI (`vcu`), TikTok Uploader & WebGUI Dashboard
* **CLI (`Typer + Rich`):** Đầy đủ lệnh `vcu init`, `vcu doctor`, `vcu mcp-doctor`, `vcu docs` (mở hoặc xuất lại bộ tài liệu `.md`/`.html`), `vcu config show|set|reset`, `vcu lore show|reset-state`, `vcu assets check`, `vcu news fetch`, `vcu script brief|validate`, `vcu render [--dry-run]`, `vcu stage <tts|lipsync|edit>`, `vcu tiktok auth-check|upload`, `vcu mcp [--transport stdio|sse --port 8766]`, `vcu web`.
* **TikTok Uploader (`engines/tiktok_uploader.py`):** Bọc `tiktok-uploader` (Playwright + cookie Netscape `data/tiktok_cookies.txt`), mặc định `visibility="private"`, tự bật nhãn **AI-generated content**, hỗ trợ `schedule_time` (`+07:00`), chế độ `--dry-run`, và tự chụp ảnh màn hình lỗi nếu gặp Captcha.
* **WebGUI Dashboard (`src/vcu_studio/web/`):** Zero-build **FastAPI + Jinja2 + HTMX + Tailwind CDN** gồm các trang: `/` (GPU VRAM monitor + Live Logs WebSocket), `/episodes` (xem trước video + sửa caption + đăng TikTok), `/studio` (săn tin + sinh brief + validate + render), `/lore` (quản lý 10 nhân vật, 7 địa điểm, sổ nợ, assets), `/settings` (chỉnh toàn bộ `config.yaml` + chạy `vcu doctor`), và `/docs` (trình xem trực tiếp Tài liệu Kiến trúc Kỹ thuật & Hướng dẫn Sử dụng HTML ngay trên Dashboard).

## 8. Lộ trình Triển khai Chuẩn TDD (6 Phase — Test First, Code Second trong `devapp`)

> **Chỉ thị bắt buộc cho AI Agent:** Mọi Phase dưới đây phải thực thi bên trong container **`devapp`** và tuân thủ nghiêm ngặt chu trình **Write Tests (RED)** $\rightarrow$ **Implement Code (GREEN)** $\rightarrow$ **Refactor + 100% Coverage** $\rightarrow$ **Update `skills/`** $\rightarrow$ **Commit vào nhánh `dev`**.

### Phase 0: Khởi tạo Container `devapp`, Git, `AGENT.md`, `skills/` & CI/CD
* Tạo `Containerfile` và `scripts/setup_devapp.sh`, chạy script để build image, khởi tạo container `devapp` (gắn GPU RTX 3060 CDI + mount `/workspace/vcu-studio`, mở port `8765` cho WebGUI và `8766` cho MCP SSE) và cài đặt toàn bộ môi trường `/opt/vcu-venv` + Playwright Chromium.
* Khởi tạo Git repo với nhánh `main` (commit khởi tạo ban đầu) và tách nhánh `dev`.
* Tạo `AGENT.md`, `CLAUDE.md`, `CHANGELOG.md`, toàn bộ khung thư mục `skills/` (7 file `SKILL.md` khởi tạo), `pyproject.toml` (tách optional dependencies `[gpu]`, cấu hình sẵn `pytest-cov` bắt buộc `--cov-fail-under=100 --cov-branch`, `ruff`, `mypy`).
* Tạo `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `scripts/devapp-exec.sh`, `scripts/ci_local.sh`, `scripts/release.sh`.
* *Gate:* Xác nhận `devapp` nhận diện được GPU (`nvidia-smi`), FFmpeg (`h264_nvenc`), `/opt/vcu-venv` và `scripts/ci_local.sh` chạy xanh trên nhánh `dev`.

### Phase 1: Config, HTML Parser, Lore Manager & Core CLI (TDD trong `devapp`)
* **Step 1 (Tests First):** Viết đầy đủ `tests/unit/test_config.py`, `tests/unit/test_html_parser.py`, `tests/unit/test_lore_manager.py`, `tests/unit/test_cli_core.py`, `tests/regression/test_regression_world_bible.py` (xác nhận parse đủ 10 nhân vật, 7 địa điểm, 3 phases, atomic write & backup). Chạy `pytest` trong `devapp` xác nhận **RED**.
* **Step 2 (Implementation):** Viết `config.py`, `html_parser.py`, `lore_manager.py`, `cli.py` (nhóm lệnh `init`, `doctor`, `config`, `lore`, `assets`).
* **Step 3 (Verify & Evolve):** Chạy `pytest --cov=vcu_studio --cov-branch --cov-fail-under=100` trong `devapp` pass 100%, cập nhật bài học vào `skills/`, commit lên `dev`.

### Phase 2: News Scraper & Script Builder Layer (TDD trong `devapp`)
* **Step 1 (Tests First):** Viết `tests/unit/test_news_scraper.py`, `tests/unit/test_script_builder.py`, `tests/regression/test_regression_script_timing.py` (test ước lượng thời lượng 45–60s, lọc chủ đề nhạy cảm, tự động trích Easter Eggs từ sổ nợ Bà Tám, cảnh báo thiếu assets). Xác nhận **RED**.
* **Step 2 (Implementation):** Viết `news_scraper.py`, `script_builder.py` và bổ sung `vcu news`, `vcu script brief|validate`.
* **Step 3 (Verify & Evolve):** Đạt 100% pass & 100% coverage trong `devapp`, cập nhật `skills/`, commit lên `dev`.

### Phase 3: Local Video Factory (TDD với Adapter Injection trong `devapp`)
* **Step 1 (Tests First):** Viết `tests/unit/test_vram_guard.py`, `tests/unit/test_tts_engine.py`, `tests/unit/test_lipsync_engine.py`, `tests/unit/test_shot_director.py`, `tests/unit/test_video_editor.py`, `tests/integration/test_pipeline_dryrun.py`, `tests/regression/test_regression_vram_sequence.py` (xác minh giải phóng VRAM giữa các stage và fallback encoder). Xác nhận **RED**.
* **Step 2 (Implementation):** Viết `vram_guard.py`, `tts_engine.py` (`edge_tts` + `f5_tts`), `lipsync_engine.py` (`static_zoom` + `liveportrait`/`echomimic`), `shot_director.py`, `video_editor.py` (`faster-whisper` + FFmpeg NVENC/CPU) và lệnh `vcu render`, `vcu stage`.
* **Step 3 (Verify & Evolve):** Chạy pass 100% & 100% coverage + test thực tế `vcu render --script tests/fixtures/sample_ep01.json --dry-run` trong `devapp` xuất ra `ep_001_final.mp4`. Cập nhật `skills/engineering/local-gpu-pipeline/SKILL.md`, commit lên `dev`.

### Phase 4: TikTok Uploader, MCP Server (Stdio/SSE) & Sandbox Installer Bundle (TDD trong `devapp`)
* **Step 1 (Tests First):** Viết `tests/unit/test_tiktok_uploader.py`, `tests/integration/test_mcp_server.py` (kiểm tra đủ 5 Resources, 1 Prompt, 8 Tools qua cả `stdio` và `sse`), `tests/integration/test_sandbox_installer.py` (test `packaging/build_mcp_bundle.sh` và `install-mcp-sandbox.sh` tự cấu hình `.claude.json`, `mcp_config.json`, `config.toml` và copy skills trong thư mục giả lập `ai-agents`), `tests/regression/test_regression_e2e_mcp_flow.py`. Xác nhận **RED**.
* **Step 2 (Implementation):** Viết `tiktok_uploader.py`, `mcp_server.py`, lệnh `vcu mcp-doctor`, bộ đóng gói `packaging/` (`build_mcp_bundle.sh`, `install-mcp-sandbox.sh`, `uninstall-mcp-sandbox.sh`, `README-SANDBOX.md`), hoàn thiện `skills/director/vcu-director/SKILL.md` và `.claude/commands/vcu-episode.md`.
* **Step 3 (Verify & Evolve):** Pass 100% & 100% coverage trong `devapp`, cập nhật `skills/`, commit lên `dev`.

### Phase 5: WebGUI Dashboard, Bộ Tài liệu Kỹ thuật & Hướng dẫn Sử dụng (`.md` + `.html`) & Release `v1.0.0`
* **Step 1 (Tests First):** Viết `tests/unit/test_job_manager.py`, `tests/integration/test_web_dashboard.py` (kiểm tra HTTP 200 cho `/`, `/episodes`, `/studio`, `/lore`, `/settings`, `/docs/architecture`, `/docs/user-guide`, WebSocket logs, trigger render, cập nhật `config.yaml`) và `tests/integration/test_docs_integrity.py` (xác minh tồn tại, cấu trúc HTML hợp lệ, không broken link và đồng bộ nội dung của cả 4 file `docs/architecture.md`, `docs/architecture.html`, `docs/user-guide.md`, `docs/user-guide.html`). Xác nhận **RED**.
* **Step 2 (Implementation):**
  * Viết `job_manager.py`, `web/app.py`, routes và templates HTMX/Tailwind (tích hợp tab xem tài liệu trực tiếp trên Dashboard) + lệnh `vcu docs`.
  * Biên soạn hoàn chỉnh bộ 4 file tài liệu chính thức theo đúng Mục 4:
    * `docs/architecture.md` & `docs/architecture.html` (Tài liệu kiến trúc kỹ thuật dự án chi tiết ở mức hệ thống, kèm sơ đồ SVG/Mermaid trực quan).
    * `docs/user-guide.md` & `docs/user-guide.html` (Cẩm nang hướng dẫn sử dụng chi tiết full công đoạn với cả `claude-cli` và `agy-cli`, WebGUI và Troubleshooting).
* **Step 3 (Release `v1.0.0` & Tạo MCP Bundle):**
  * Chạy `scripts/ci_local.sh` và `packaging/build_mcp_bundle.sh` trong `devapp` đảm bảo **0 lint errors, 0 mypy errors, 100% regression pass, 100% branch coverage** và sinh sẵn `dist/vcu-mcp-bundle-v1.0.0.tar.gz` (kèm trọn bộ `docs/`).
  * Cập nhật lần cuối toàn bộ `skills/` và `CHANGELOG.md`.
  * Merge `dev` $\rightarrow$ `main` và gắn tag **`v1.0.0`** kích hoạt quy trình release CI/CD.

## 9. Ràng buộc Kỹ thuật Bắt buộc

* **Container Isolation (`devapp` vs `ai-agents`):** Toàn bộ thực thi code nặng, cài đặt thư viện GPU/Playwright, tải model và chạy test phải thực hiện trong `devapp`; gói cài đặt MCP vào sandbox `ai-agents` phải gọn nhẹ, không kéo theo dependency GPU và kết nối với `devapp` qua MCP SSE (`127.0.0.1:8766`) hoặc Stdio.
* **Đồng bộ Tài liệu Song ngữ Định dạng (`.md` & `.html`):** Các file `.html` trong `docs/` phải là file HTML5 độc lập (self-contained CSS + inline SVG diagrams, không phụ thuộc CDN bắt buộc khi mở offline), trình bày rõ ràng, có mục lục điều hướng (TOC) và thanh chuyển đổi nhanh giữa Kiến trúc Kỹ thuật và Hướng dẫn Sử dụng.
* **Python 3.11+**, type hints đầy đủ (`mypy --strict`), Pydantic v2.
* **Portable Path:** Không hardcode đường dẫn tuyệt đối của host; dùng `VCU_HOME` hoặc project root (`/workspace/vcu-studio` trong container).
* **Atomic Write & Backup:** Mọi thao tác ghi `config.yaml` và `universe_state.json` phải ghi file tạm rồi `os.replace`, đồng thời lưu bản sao vào `data/backups/`.
* **An toàn mặc định cho TikTok:** Không bao giờ đăng `public` nếu không có cờ tường minh; luôn hỗ trợ `--dry-run` ở cả khâu render lẫn khâu upload.