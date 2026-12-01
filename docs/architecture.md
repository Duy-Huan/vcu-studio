# VCU Studio — Tài liệu Kiến trúc Kỹ thuật

> Nhà máy video TikTok cho kênh **Anh em Vườn Cừa**: săn tin → kịch bản châm biếm 4 lớp → diễn viên AI 3D đã khóa
> → giọng nói + khẩu hình → hậu kỳ bối cảnh thật làng Hương Trà (Tam Kỳ) → đăng TikTok. Mọi video **61–90 giây**.
>
> Bản HTML (sơ đồ SVG, mở offline): [architecture.html](architecture.html) · Hướng dẫn sử dụng: [user-guide.md](user-guide.md)
> · Luật phát triển: [AGENT.md](../AGENT.md)

## 1. Tổng quan hệ thống & phân tách hạ tầng

Ba môi trường tách biệt, mỗi môi trường làm đúng một việc:

| Môi trường | Vai trò | Thành phần |
|---|---|---|
| **Host Fedora** | Giữ mã nguồn, GPU, Podman rootless | `/mnt/sda1/.../vcu-studio` (repo), NVIDIA driver + CDI spec, `scripts/vcu-container.sh` |
| **Container `vcu-studio`** | *Mọi* lệnh dev/test/render/MCP | Image `vcu-studio:latest` (CUDA 12.4, Python 3.11 `/opt/vcu-venv`, FFmpeg NVENC, Playwright), ComfyUI + FLUX, JoyVASA/LivePortrait (`/opt/joyvasa-venv`) |
| **Studio** (`vcu-studio`) | Làm video: claude, agy, codex chạy bên trong, user thường | Mã nguồn đóng sẵn trong image, MCP stdio cục bộ, thư mục video do người dùng chọn |

```mermaid
flowchart LR
  subgraph HOST["Host Fedora (Podman rootless, RTX 3060 12GB)"]
    REPO[(repo vcu-studio)]
    CACHE[(volume vcu-studio-cache<br/>model weights)]
    subgraph C["container vcu-studio"]
      CLI[vcu CLI]
      MCP[MCP server stdio]
      WEB[WebGUI :8765]
      COMFY[ComfyUI :8188<br/>FLUX + Kontext]
      GPU[[CUDA via CDI]]
    end
  end
  subgraph SB["sandbox ai-agents"]
    AG[claude-cli / agy-cli / codex]
  end
  REPO -- "bind /workspace/vcu-studio" --> C
  CACHE -- "/root/.cache" --> C
  AG -- "MCP stdio (cùng container studio)" --> MCP
  AG -. "browser" .-> WEB
```

- **Mount:** repo host ↔ `/workspace/vcu-studio` (bind, `--security-opt=label=disable` để tránh SELinux chặn); weights
  nằm trong volume `vcu-studio-cache` → `/root/.cache/vcu-models` (không nằm trong image, không vào git).
- **GPU:** `--device nvidia.com/gpu=all` qua CDI; nếu host chưa có CDI spec thì `vcu-container.sh up` lùi về CPU và báo cách sửa.
- **Cổng (chỉ bind 127.0.0.1):** `8765` WebGUI, `8188` ComfyUI. MCP không mở cổng.
- **Bộ nhớ dùng chung:** `--shm-size=8g` cho DataLoader/FFmpeg.

## 2. Kiến trúc nội bộ phân tầng & Dependency Injection

```mermaid
flowchart TB
  subgraph Shell["Vỏ mỏng (không chứa nghiệp vụ)"]
    CLI[cli.py · Typer]
    MCPS[mcp_server.py · FastMCP]
    WEBA[web/app.py · FastAPI + HTMX]
  end
  SVC[service.StudioService<br/>@safe → JSON ok/code]
  subgraph Engines["engines/"]
    NEWS[news_scraper] --> SB[script_builder]
    IMG[image_gen + character_model]
    PIPE[pipeline] --> TTS[tts_engine] & LIP[lipsync_engine] & SHOT[shot_director] & ED[video_editor]
    UP[tiktok_uploader]
  end
  subgraph Core["core/"]
    LORE[lore_manager] --- PARSER[html_parser]
    JOBS[job_manager · SQLite]
    VG[vram_guard]
    POL[duration_policy]
    RUN[runner.Runner]
    ATOM[atomic]
  end
  ADP[[Adapter thật: FFmpeg · ComfyUI HTTP · JoyVASA · edge-tts · Whisper · Playwright · NVML]]
  CLI & MCPS & WEBA --> SVC --> Engines --> Core
  Engines -. Protocol .-> ADP
```

- **Một lớp điều phối duy nhất:** `service.StudioService`. CLI, MCP và WebGUI chỉ gọi vào đây. Mỗi method công khai
  được bọc `@safe`: không bao giờ raise, luôn trả `{"ok": bool, ..., "code": ...}`; mã lỗi máy đọc được (vd.
  `DURATION_TOO_SHORT`, `CHARACTER_LOCK`) lấy từ thuộc tính `code` của exception.
- **Protocol + DI:** mọi phần cứng/dịch vụ ngoài đi qua Protocol — `Runner` (lệnh ngoài), `TtsBackend`,
  `LipsyncBackend`, `ImageBackend`/`HttpClient` (ComfyUI), `Aligner` (Whisper), `VramProbe` (NVML). Test tiêm bản fake
  nên **100% line + branch coverage** chạy được trên runner GitHub không GPU.
- **`pipeline.make_deps(cfg, root, runner, dry_run)`** chọn backend thật hay fake: `--dry-run` = tone TTS + Ken Burns
  tĩnh + `PassthroughAligner` + `NullProbe` + libx264 ultrafast 12fps (vẫn 1080x1920, vẫn bị chặn > 61s).
- **Luật thời lượng** là một nguồn chân lý: `core/duration_policy.py` (61 ≤ t ≤ 90s, mục tiêu 68–78s), kiểm ở 4 chốt
  (brief, validate kịch bản, editor sau encode, uploader).

## 3. MCP Server (FastMCP) & giao thức AI Agent

MCP chỉ chạy qua stdio. Trong studio, agent khởi chạy trực tiếp `vcu mcp` (cấu hình do `installer.py` ghi lúc khởi động).

| Loại | Tên | Vai trò |
|---|---|---|
| Resource | `vcu://bible/characters` · `vcu://bible/locations` · `vcu://bible/phases` · `vcu://state/lore` · `vcu://config/current` | Đọc canon (10 nhân vật, 14 bối cảnh, 3 phase), state theo tập, config |
| Prompt | `vcu_write_satire_episode(topic, characters)` | Prompt Showrunner nhúng `DirectorBrief` + luật > 1 phút |
| Tool | `fetch_vn_trending_news(limit)` | Tin nóng từ **báo chính thống** (VnExpress, Tuổi Trẻ, Thanh Niên, VietnamPlus/TTXVN, Nhân Dân, VTV), xếp theo chủ đề làng, lọc chủ đề nhạy cảm |
| Tool | `analyze_news_for_satire(title, url, summary)` | Đạo diễn nghệ thuật B1: bài báo chính thống → hiện tượng xã hội, nghịch lý, cast/bối cảnh gợi ý, thủ pháp châm biếm; chặn nguồn không chính thống + chủ đề cấm (`SATIRE_BLOCKED`) |
| Tool | `plan_episode_story(title, url, summary, angle, characters, scene_id)` | Logline + nhịp 4 hồi (ngân sách từ, payoff, Easter Egg, nguồn) + dialogue guide + brief → `output/ep_XXX/story_plan.json` |
| Tool | `get_dialogue_guide(characters)` | Biên kịch: giọng, tính cách, running gag, câu cửa miệng, từ Quảng Nam |
| Tool | `review_script_craft(script_json)` | Phê bình: chấm 0–100 (nguồn chính thống, `fact_basis`, hiện tượng, phương ngữ, cast, Easter Egg, twist, setup); < 70 hoặc chủ đề cấm → `CRAFT_REVIEW_FAILED` kèm gợi ý |
| Tool | `plan_shot_actions(script_json)` | Đạo diễn hình ảnh: hành động cơ thể (cho image-to-video) + máy quay (wide / closeup / cutaway) từng câu |
| Tool | `prepare_script_brief(topic, characters, scene_id, use_news)` | Cast, bối cảnh, Easter Egg, setup cần trả, khoảng số từ 185–250 |
| Tool | `save_and_validate_script(script_json)` | Kiểm `EpisodeScript` (61–90s), lưu `output/ep_XXX/script.json` |
| Tool | `produce_episode_video(script_path, dry_run)` | Render nền (job) TTS → lip-sync → edit |
| Tool | `get_job_status(job_id)` | Trạng thái, kết quả, log của job |
| Tool | `commit_episode_lore(script_path, video_path)` | Đưa tập vào canon (từ chối video ≤ 60s) |
| Tool | `upload_to_tiktok(video_path, caption, hashtags, visibility, schedule_time, allow_public, dry_run)` | Mặc định `private`, nhãn AI, chặn < 61s |
| Tool | `update_studio_config(key, value)` | Sửa `config.yaml` (không cho `duration.min_sec` ≤ 60) |
| Tool | `generate_reference_assets(only, ids, backend, overwrite, locations, season)` | Sinh master / bộ diễn viên / cảnh / keyframe |
| Tool | `lock_character_master(id)` · `unlock_character_master(id)` | Khóa/mở master — chỉ khi người dùng duyệt |

Mọi tool trả JSON `{"ok": true, ...}` hoặc `{"ok": false, "error": "...", "code": "..."}`; agent đọc `code` để tự sửa
(vd. `DURATION_TOO_SHORT` kèm `words_delta`). `vcu mcp-doctor` kiểm đủ tool, resource và prompt.

## 4. Lore Engine & data schemas

```mermaid
flowchart LR
  HTML[proposal-vu-tru-xom-lang.html] -- "vcu init (html_parser)" --> BIBLE[(data/world_bible.json)]
  HTML --> SEED[(universe_state.seed.json)] --> STATE[(data/universe_state.json)]
  BIBLE & STATE --> BRIEF[DirectorBrief] --> SCRIPT[EpisodeScript] -- "commit_episode_lore" --> STATE
```

- **`world_bible.json`** (canon, sinh từ proposal HTML): `characters[]` (id, tên, tạo hình, tính cách, `voice`
  edge/F5, `image`), `conflicts[]`, `locations[]` (id, tên, `frequency`, mô tả, `scene_image`, `character_crops`
  left/center/right), `phases[]`.
- **`universe_state.json`** (tiến triển theo tập): `episode_count`, `current_phase`, `open_setups[]`, sổ nợ Bà Tám,
  trạng thái nhân vật, `canon_events[]`. `seed` để reset (`vcu lore reset-state`).
- **`EpisodeScript`**: `title, topic, summary, location_id, characters[]`, 4 lớp thoại `hook / banter / twist /
  post_credit` (mỗi dòng: `character_id, text, emotion, pause_after_sec, vocal_fx`), `easter_eggs[]`,
  `pays_off_setup_id`, `new_setup`, `debt_changes[]`, `status_updates{}`, `canon_events[]`, `hashtags[]`, `caption`.
- **Atomic write:** `core/atomic.atomic_write_text` ghi file tạm rồi `os.replace`, giữ 5 bản xoay vòng trong
  `data/backups/`. Áp dụng cho `config.yaml`, `universe_state.json`, `world_bible.json`, `character_locks.json`.
- **`data/jobs.db`** (SQLite, `core/job_manager`):
  `jobs(id, kind, status ∈ queued|running|done|failed, created, updated, result JSON, error)` và
  `job_logs(id, job_id, ts, line)`. Render chạy trên thread nền; CLI/MCP/WebGUI đọc cùng DB.

## 5. Hệ thống hình ảnh: diễn viên AI fix cứng & bối cảnh Hương Trà

Giống studio phim 3D: mỗi nhân vật là **một diễn viên AI** có bộ ảnh tham chiếu cố định, video chỉ dựng từ bộ đó.

```mermaid
flowchart LR
  T2I["FLUX.1-dev txt2img<br/>--only masters"] --> M[master.png<br/>chính diện, nền xám]
  M -- "người dùng duyệt" --> L["vcu assets lock<br/>sha256 → character_locks.json"]
  L --> K["FLUX.1 Kontext (ảnh → ảnh)<br/>--only model"]
  K --> P["24 ảnh: 5 góc · 9 biểu cảm<br/>5 góc mặt · 4 khẩu hình + hero"]
  P --> S[sheet · expressions · faces · manifest.json]
  L --> KF["--only keyframes<br/>nhân vật × 14 bối cảnh"]
```

- **`engines/character_model.py`:** đường dẫn bộ ảnh, khóa sha256 (`data/character_locks.json`), ghép sheet, manifest.
  Master đã khóa **không bao giờ** bị sinh lại (kể cả `--overwrite`); ảnh dẫn xuất của nhân vật chưa khóa bị `blocked`;
  master bị sửa sau khi khóa → `CharacterLockError` (`CHARACTER_LOCK`). Agent không tự lock/unlock.
- **`engines/image_gen.py`:** dựng `ImageRequest` (prompt, seed ổn định theo id, kích thước sinh 832x1472 → 1080x1920),
  backend `ComfyUIBackend` gọi `POST /prompt` + poll `/history`; với ảnh có `reference` thì upload master qua
  `POST /upload/image` và chạy đồ thị Kontext (`LoadImage → FluxKontextImageScale → VAEEncode → ReferenceLatent →
  FluxGuidance 2.5`, negative `ConditioningZeroOut`). Backend `illustrated` (Pillow) là bản vẽ dự phòng không GPU.
- **Bối cảnh:** 14 địa điểm làng Hương Trà như ảnh chụp thật (sưa/đa cổ thụ, nhà cấp 4 ngói đỏ tường vôi, sông Tam Kỳ):
  7 nền gốc + quán nhậu ven sông, karaoke xóm, bến sông Tam Kỳ, chợ sáng, cà phê võng, mì Quảng & cơm gà, sân đình.
  `SCENE_PROMPTS` khớp 1-1 với `locations` (test ép). Mùa (`config.season`) đổi cả prompt lẫn grade hậu kỳ.
- **Nhiều góc máy cho mỗi bối cảnh (`engines/scene_angles.py`, `--only angles`):** ảnh bối cảnh gốc là toàn cảnh; 8 góc
  khác được Kontext dẫn xuất *từ chính ảnh gốc* (giữ nguyên cây, nhà, đường): `aerial` (flycam), `high_angle`,
  `low_angle`, `reverse` (quay ngược 180°), `side_left`, `side_right`, `medium`, `detail` (cận đồ vật). Lưu ở
  `assets/scenes/<id>/<góc>.png` kèm `sheet.png` (3x3) và `manifest.json`. Góc của bối cảnh chưa có ảnh gốc bị `blocked`;
  bối cảnh không cần khóa như nhân vật. Mỗi góc có chuyển động máy riêng (`CAMERA_MOVES`: flycam kéo ra, low-angle đẩy vào…).
- **Ảnh tham khảo bên thứ ba** (`assets/references/`) chỉ để người đọc prompt — không commit, không img2img, không vào video.

## 6. Pipeline đa phương tiện & quản lý VRAM 12GB

```mermaid
sequenceDiagram
  participant P as Pipeline
  participant G as VramGuard
  participant T as TTS (edge_tts)
  participant L as JoyVASA + LivePortrait
  participant W as Whisper
  participant F as FFmpeg NVENC
  P->>G: stage("tts") need 4000MB
  G->>T: câu thoại → wav (+ chuỗi FX giọng)
  G-->>P: release (gc + empty_cache)
  P->>G: stage("lipsync") need 9000MB
  G->>L: keyframe + wav → clip miệng/đầu chuyển động (paste-back 1080x1920)
  G-->>P: release
  P->>G: stage("whisper") need 3000MB
  G->>W: căn thời gian phụ đề
  P->>G: stage("encode") need 500MB
  G->>F: shot → concat → mix -14 LUFS → grade + .ass → mp4
  F-->>P: ffprobe gate ≥ 61s
```

- **VramGuard:** trước mỗi stage đo VRAM trống (NVML); thiếu thì giải phóng (`gc.collect` + `torch.cuda.empty_cache`),
  vẫn thiếu → `VramError`. Sau stage luôn giải phóng. Ngân sách: tts 4000 · lipsync 9000 · whisper 3000 · encode 500 MB.
  ComfyUI phải tắt khi render (FLUX Kontext chiếm gần hết 12GB).
- **TTS (`tts_engine`):** `edge_tts` (giọng `vi-VN` NamMinh/HoaiMy, pitch/rate riêng từng nhân vật, lựa chọn hiện tại)
  hoặc `f5_tts` (clone từ `assets/voices/<id>/<emotion>.wav`). Text normalizer đọc số/tiền/viết tắt; cắt lặng đầu/cuối.
- **Lip-sync (`lipsync_engine`, Tầng B):** `JoyVasaLipsync` — audio → chuyển động mặt (HuBERT + motion generator) →
  LivePortrait **chế độ thú**, crop mặt → animate → stitch + paste-back vào keyframe. Ảnh nguồn theo thứ tự: keyframe
  đúng bối cảnh → hero → master đã khóa. Lỗi nhận diện mặt → shot đó lùi về Ken Burns tĩnh (render không gãy).
- **Shot director:** shot 1 là toàn cảnh; mỗi câu là một shot cận theo người nói; vị trí nhân vật trong ảnh nền theo
  `character_crops` (1 người: center · 2: left/right · 3: left/center/right); Ken Burns zoom 1.00 → 1.06;
  thêm đoạn giữ cảnh cuối cho tới ≥ 61.5s. Khi bối cảnh có bộ góc máy: đầu mỗi hồi mới (twist, post-credit) chèn
  **cutaway** 1.5s sang một góc khác trong lúc câu thoại chạy như lồng tiếng, rồi cắt về người nói với clip lip-sync
  tua đúng tới chỗ đó (`clip_offset` → `ffmpeg -ss`); câu ngắn hơn 3.5s không bị cắt. Đoạn giữ cuối chia thành các
  shot ≤ 4s, mỗi shot một góc máy với chuyển động riêng; các góc xoay vòng, không lặp liền nhau.
- **Phụ đề `.ass`:** chia cụm chữ theo timeline Whisper, font Montserrat ExtraBold (`assets/fonts`), viền đen, end-card "NHẸN TẬP SAU" ở cuối video.
- **Âm thanh:** giọng thoại 0 dB, nhạc nền −22 dB (chỉ khi có `assets/sfx/bgm.*`), tiếng hành động −12 dB, rồi
  `loudnorm I=-14:TP=-1.5:LRA=11` (**-14 LUFS**). **Không có tiếng môi trường lặp** (chim, gió, sông) và không có lớp ồn
  nền. Tiếng đạo cụ chỉ phát khi `action` hoặc `beat` tả đúng hành động gây ra tiếng (lời thoại nhắc tới không tính),
  tối đa 3 tiếng một tập.
- **Hình ảnh cuối:** grade `huong_tra_<season>` + burn phụ đề, encode `h264_nvenc` (lùi `libx264` nếu không có GPU),
  `ffprobe` kiểm thời lượng; dưới 61s → xóa file và báo `DURATION_TOO_SHORT`.

### Storyboard điện ảnh & kiểm tra chất lượng clip

- **`engines/storyboard.py`:** kịch bản có `shot` thì mỗi đoạn mở đầu bằng ảnh riêng do Qwen-Image-Edit ghép từ master
  đã khóa và bối cảnh; có contact sheet để duyệt; cache theo prompt + `take` + ảnh tham chiếu. Luồng khung nhóm
  Phantom-Wan chỉ còn cho kịch bản cũ không có `shot`.
- **`engines/clip_qc.py`:** lấy mẫu 2 khung/giây. Trong lúc render, khung đen ở bất kỳ vị trí nào làm clip bị loại; mỗi
  lần loại ghi `render_status.jsonl`, hai lần liền cùng loại lỗi thì dừng. `vcu qc` thêm kiểm tra độ dài, tiếng của
  video cuối (lỗi) và đứng hình, giật khung, lệch màu (cảnh báo). Ngưỡng đo trên clip thật; không đánh giá được danh
  tính nhân vật hay khẩu hình.

### Render farm: GPU local + Google Colab

- `engines/render_farm.py`: hàng đợi tập dùng chung, worker nào rảnh nhận tập kế; loại worker mất GPU, thử lại tập lỗi.
- `engines/farm_setup.py`: kiểm tra mọi tập (giả lập setup cốt truyện trong bộ nhớ), tái dùng giọng khi lời thoại không
  đổi (giữ cache clip), pipeline Colab không chạm card local.
- `engines/colab_client.py`: `ColabVideoClient` cùng giao diện `VideoClient` với ComfyUI local, gọi `vcu-colab`
  (new/upload/exec/download/stop); job chạy nền trên VM và được thăm dò, không giữ một lệnh `exec` 20 phút.
- `engines/colab_worker.py`: file duy nhất tải lên VM (chỉ thư viện chuẩn): cài ComfyUI đúng commit, tải đúng model
  workflow cần, chạy trên server chỉ nghe localhost.

## 7. TikTok Publisher & bảo mật phiên đăng nhập

- `engines/tiktok_uploader.py` bọc thư viện `tiktok-uploader` (Playwright Chromium headless), nạp cookie Netscape
  `data/tiktok_cookies.txt` (gitignore). `vcu tiktok auth-check` kiểm định dạng 7 cột, có `sessionid`/`sid_tt`, chưa hết hạn.
- **An toàn mặc định:** `visibility="private"`; `public` chỉ khi có cả `visibility=public` **và** `allow_public=true`;
  luôn bật nhãn **AI-generated**; `--dry-run` không mở trình duyệt; từ chối file < 61s.
- Hẹn lịch `schedule_time` theo giờ `+07:00`. Lỗi (Captcha, selector đổi…) → ghi `output/diagnostics/` kèm ảnh chụp
  màn hình để người dùng xử lý tay.

## 8. WebGUI Dashboard

`vcu web` (FastAPI + Jinja2 + HTMX, cổng `8765`) — vỏ mỏng gọi `StudioService`, đọc cùng `jobs.db`:

| Trang | Nội dung |
|---|---|
| `/` | VRAM GPU (NVML), danh sách job gần nhất, log job real-time qua WebSocket `/ws/jobs/{id}` |
| `/episodes` | Các tập đã render (`output/ep_XXX/`), xem video, caption/hashtag, đăng TikTok (mặc định private, dry-run) |
| `/studio` | Sinh brief, validate kịch bản JSON, kích hoạt render nền |
| `/lore` | 10 nhân vật (trạng thái khóa master), 14 bối cảnh, sổ nợ, setup đang mở |
| `/settings` | Xem/sửa `config.yaml` (qua `update_config`, vẫn chặn `min_sec` ≤ 60), chạy doctor |
| `/docs/architecture` · `/docs/user-guide` | Xem 2 tài liệu HTML này ngay trên dashboard |

WebSocket đọc `job_logs` theo con trỏ id tăng dần mỗi giây và đóng khi job `done|failed`.

## 9. CI/CD, kiểm thử & phát hành

- **TDD nghiêm ngặt:** test trong `tests/unit|integration|regression` viết trước; gate mỗi commit: `ruff check`,
  `ruff format --check`, `mypy --strict`, `pytest` 100% line + branch (`scripts/ci_local.sh`, chạy trong container).
- **Regression bắt buộc:** luật > 1 phút (`test_regression_duration_rule.py`), world bible đủ 10/14/3/4, thứ tự VRAM,
  luồng MCP end-to-end; `tests/integration/test_docs_integrity.py` giữ 4 file tài liệu hợp lệ và đồng bộ.
- **GitHub Actions** chỉ chạy CPU: `ci.yml` (gate trên push/PR vào `dev`, `main`), `release.yml` (tag `vX.Y.Z` →
  test → GitHub Release kèm ghi chú phát hành). Việc GPU (FLUX, video,
  render thật) chỉ chạy trong container local; video `output/` không bao giờ vào git.
- **Studio:** `scripts/vcu-container.sh studio build --output <thư mục>` (`Containerfile.studio`: image công cụ + Claude CLI, `agy`,
  Codex + mã nguồn). Container dev là `vcu-studio-dev`. Không có cài đặt agent nào trên host.
- **Git:** `main` = bản phát hành gắn tag; nhánh tính năng → PR → CI xanh → merge. Đồng bộ `fetch` + `pull --ff-only`
  trước mỗi phiên.

## Flow chính thức end-to-end và mô hình cần thiết

| Bước | Việc làm | Mô hình | Dung lượng | `models` |
|---|---|---|---|---|
| 1. Ảnh gốc | Master nhân vật, ảnh bối cảnh | FLUX.1-dev fp8 | 17,2 GB | `dev` |
| 2. Bộ diễn viên AI | 24 ảnh/nhân vật từ master đã khóa | FLUX.1 Kontext, T5-XXL, CLIP-L, VAE | 17,4 GB | `kontext` |
| 3. Góc máy | 5 góc quanh mỗi bối cảnh (**phương án A**) | Qwen-Image-Edit 2511, Qwen2.5-VL 7B, VAE, LoRA Lightning 4 bước, LoRA đổi góc (fal) | ~31 GB | `angles` |
| 4. Kịch bản + giọng | Tool châm biếm, TTS | edge_tts (dịch vụ online) | – | – |
| 5. Khung cả nhóm | Asset → một khung đủ dàn diễn viên | Phantom-Wan 14B, UMT5-XXL, Wan VAE | 22 GB | `wan` |
| 6. Thoại + hành động | Khớp miệng, cử chỉ, cảnh hành động | Wan 2.1 I2V 14B 480p, InfiniteTalk multi, CLIP Vision H, LoRA lightx2v, wav2vec2 (+ UMT5, VAE ở bước 5) | 23,7 GB | `talk` |
| 7. Phụ đề + dựng | Căn thời gian, ghép, -14 LUFS, cổng ≥ 61s | faster-whisper small; FFmpeg | ~0,5 GB | `whisper` |

- Tải tất cả: `scripts/vcu-container.sh models flow`. `scripts/vcu-container.sh build` tự chạy bước này sau khi build image
  (`VCU_SKIP_MODELS=1` để bỏ qua). File đã có thì không tải lại. Tổng khoảng 112 GB trong volume `vcu-studio-cache`.
- Mô hình nằm trong volume, không nằm trong image.
- JoyVASA/LivePortrait **không thuộc flow chính** (chỉ dùng cho bản nháp `video_engine: kenburns`).
- Giấy phép: bước 3 là Apache-2.0. FLUX.1-dev và Kontext dùng giấy phép phi thương mại cho trọng số (ảnh đầu ra có điều
  khoản riêng) — cần đọc lại trước khi bật kiếm tiền. Giấy phép bước 5–6 cần kiểm tra theo trang từng mô hình.

**Sinh một lần, dùng mãi (asset):** master + bộ diễn viên (`assets/characters/`), bối cảnh + góc máy (`assets/scenes/`),
khung cả nhóm theo (dàn diễn viên, bối cảnh, góc máy) (`assets/stages/<bối cảnh>/`). File đã có thì không sinh lại.
**Khung đã duyệt:** đặt ảnh 480x832 người đạo diễn đã duyệt tại `assets/stages/<bối cảnh>/<nv1>-<nv2>-<nv3>[@góc].png`
(thứ tự trái → phải); engine dùng nguyên ảnh đó, không render lại.
**Mỗi tập chỉ làm:** kịch bản → giọng → video thoại/hành động (bước 6) → phụ đề và dựng (bước 7).
Tổ hợp nhân vật hoặc bối cảnh mới sẽ dựng thêm khung nhóm một lần. Đổi mô tả bối cảnh, mô tả nhân vật hay ảnh tham
chiếu thì khung được dựng lại.
