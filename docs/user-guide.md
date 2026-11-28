# VCU Studio — Hướng dẫn Sử dụng (claude-cli & agy-cli)

> Cẩm nang từng bước từ máy trắng tới lịch đăng TikTok hằng tuần cho kênh **Anh em Vườn Cừa**.
> Bản HTML: [user-guide.html](user-guide.html) · Kiến trúc kỹ thuật: [architecture.md](architecture.md)
> · Luật phát triển: [AGENT.md](../AGENT.md)
>
> **Luật số 1:** mọi video phải dài **61–90 giây**. Hệ thống tự chặn ở 4 chốt; đừng tìm cách hạ ngưỡng.

```mermaid
flowchart LR
  A[1. Hạ tầng + MCP] --> B[2. World Bible + diễn viên AI] --> C[3. Config + TikTok]
  C --> D[4. claude-cli /vcu-episode] & E[5. agy-cli + vcu-director]
  D & E --> F[6. WebGUI duyệt + đăng] --> G[7. Troubleshooting]
```

## Công đoạn 1: Khởi tạo hạ tầng & cài MCP bundle vào sandbox

**Bước 1.1 — Container `vcu-studio` trên host** (mọi lệnh dev/render đều chạy trong container này):

```bash
git fetch --all --prune && git pull --ff-only        # luôn đồng bộ trước khi làm
scripts/vcu-container.sh up                           # build image nếu chưa có, gắn GPU qua CDI
scripts/vcu-container.sh exec vcu doctor              # GPU, FFmpeg NVENC, Playwright, config
scripts/vcu-container.sh mcp                          # MCP SSE nền: http://127.0.0.1:8766/sse
scripts/vcu-container.sh exec vcu web --port 8765     # WebGUI: http://127.0.0.1:8765
```

Không có GPU? `up` báo lệnh sửa (`sudo nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml`) và chạy CPU — chỉ đủ
cho `--dry-run`.

**Bước 1.2 — Cài bundle vào sandbox `ai-agents`** (lấy từ GitHub Release hoặc `packaging/build_mcp_bundle.sh X.Y.Z`):

```bash
tar xzf vcu-mcp-bundle-vX.Y.Z.tar.gz && cd vcu-mcp-bundle-vX.Y.Z
./install-mcp-sandbox.sh --mode sse --url http://127.0.0.1:8766/sse
```

Bundle tự cấu hình `~/.claude.json` (claude-cli), `~/.gemini/antigravity/mcp_config.json` (agy-cli),
`~/.codex/config.toml` (codex), copy skill `vcu-director` và lệnh `/vcu-episode`. Gỡ: `./uninstall-mcp-sandbox.sh`.

**Bước 1.3 — Kiểm tra kết nối:**

```bash
vcu mcp-doctor --url http://127.0.0.1:8766/sse   # phải thấy 5 resources, 1 prompt, 16 tools
```

Rồi gõ `/mcp` trong claude-cli (server `vcu-studio` = connected); trong agy-cli mở danh sách MCP server.

## Công đoạn 2: Nạp World Bible & chuẩn bị diễn viên AI / bối cảnh

**2.1 — Nạp canon** (10 nhân vật, 14 bối cảnh, 3 phase) từ proposal:

```bash
scripts/vcu-container.sh exec vcu init --from-html proposal-vu-tru-xom-lang.html
```

`--force` dựng lại `world_bible.json` từ HTML và **ghi đè** cấu hình giọng đã chỉnh tay — chỉ dùng khi cố ý.

**2.2 — Model ảnh và ComfyUI:**

```bash
scripts/vcu-container.sh models dev        # FLUX.1-dev (txt2img master + cảnh)
scripts/vcu-container.sh models kontext    # FLUX.1 Kontext (bộ diễn viên từ master)
scripts/vcu-container.sh models joyvasa    # JoyVASA + LivePortrait (khẩu hình)
scripts/vcu-container.sh comfyui           # ComfyUI :8188
```

**2.3 — Diễn viên AI fix cứng** (như studio 3D: mỗi nhân vật một bộ ảnh cố định):

```bash
G="scripts/vcu-container.sh exec vcu assets generate --backend comfyui"
$G --only masters                               # 1 master chính diện / nhân vật
# → mở assets/characters/<id>/model/master.png, duyệt bằng mắt
for c in cau_vang meo_muop ba_tam; do scripts/vcu-container.sh exec vcu assets lock $c; done   # khóa sha256
$G --only model --id cau_vang                   # 24 ảnh + hero từ master đã khóa (~3 phút/ảnh)
$G --only scenes                                # 14 bối cảnh làng Hương Trà
$G --only angles                                # 8 góc máy / bối cảnh → assets/scenes/<id>/ (từ ảnh gốc)
$G --only keyframes --location quan_tra_da_dau_ngo --id cau_vang   # nhân vật đặt vào bối cảnh
scripts/vcu-container.sh exec vcu assets check  # báo ảnh còn thiếu
```

Muốn thiết kế lại một nhân vật: `vcu assets unlock <id>` rồi sinh master mới — các ảnh cũ của nhân vật đó phải sinh lại.

**2.4 — Giọng nói:** mặc định `edge_tts` (giọng `vi-VN`, mỗi nhân vật pitch/rate riêng, không cần file mẫu). Muốn clone
giọng bằng `f5_tts`: đặt `assets/voices/<id>/<emotion>.wav` (5–10 giây, có sự đồng ý của người đọc) và
`manifest.json` chứa lời thoại của mẫu.

## Công đoạn 3: Cấu hình hệ thống & kết nối TikTok

**3.1 — `config.yaml`** (sửa qua `vcu config set` hoặc trang `/settings`, ghi atomic + backup):

| Khóa | Giá trị | Ghi chú |
|---|---|---|
| `tts_engine` | `edge_tts` \| `f5_tts` | Mặc định `edge_tts` |
| `lipsync_engine` | `joyvasa` \| `static_zoom` | `joyvasa` = khẩu hình thật (Tầng B) |
| `season` | `auto` \| `spring_bloom` \| `summer` \| `winter` | Đổi prompt cảnh + grade màu |
| `duration.min_sec` | ≥ 61 | Không bao giờ ≤ 60 |

```bash
scripts/vcu-container.sh exec vcu config show
scripts/vcu-container.sh exec vcu config set lipsync_engine joyvasa
```

**3.2 — Cookie TikTok (kênh phụ):** đăng nhập TikTok trên trình duyệt, xuất cookie dạng **Netscape** (extension
"Get cookies.txt") vào `data/tiktok_cookies.txt` (đã gitignore), rồi:

```bash
scripts/vcu-container.sh exec vcu tiktok auth-check   # cần sessionid/sid_tt còn hạn
```

**3.3 — Chế độ đăng:** mặc định `private`. Công khai: CLI cần cờ tường minh `--public`; MCP cần cả
`visibility="public"` **và** `allow_public=true`. Luôn thử `--dry-run` trước. Nhãn **AI-generated** luôn bật.

## Công đoạn 4: Sản xuất video bằng claude-cli (Claude Code)

Slash command `/vcu-episode` (skill `vcu-director` + MCP `vcu-studio`):

| Lệnh | Khi nào dùng |
|---|---|
| `/vcu-episode` | Tương tác: săn tin → brief → kịch bản → **dừng cho bạn duyệt** → render → lore → đăng private |
| `/vcu-episode --topic "Giá vàng lên đỉnh" --chars cau_vang,meo_muop,ba_tam --scene quan_tra_da_dau_ngo` | Chỉ định chủ đề, cast, bối cảnh |
| `/vcu-episode --dry-run` | Chạy thử không tốn GPU (tone TTS, ảnh tĩnh, 12fps) |
| `/vcu-episode --auto --publish` | Tự động hoàn toàn tới khi đăng (vẫn private trừ khi bạn yêu cầu công khai) |

Mẫu hội thoại khi duyệt kịch bản:

- "Đổi cú twist: Bà Tám mới là người mua vàng, giữ nguyên post-credit."
- "Thêm Easter Egg sổ nợ: Cậu Vàng còn nợ 15.000đ trà đá, Bà Tám nhắc trước mặt Mèo Mướp."
- "Câu của Thầy Hùng dài quá, tách làm 2 câu; giữ tổng 61–90s."
- "Ok render đi, dry-run trước rồi render thật."

Claude gọi `save_and_validate_script` sau mỗi lần sửa; nếu nhận `DURATION_TOO_SHORT` thì thêm thoại theo `words_delta`.

Kênh làm **châm biếm xã hội dựa trên tin thời sự chính thống**. Quy trình nghệ thuật đi qua 5 tool (agent nào gọi cũng
cùng chuẩn): `analyze_news_for_satire` (cần link bài báo chính thống) → `plan_episode_story` → viết kịch bản theo
`get_dialogue_guide` (ghi `sources` + `fact_basis`) → `review_script_craft` (≥ 70 điểm) → `plan_shot_actions`.
Chạy tay: `vcu craft analyze|plan|voices|review|actions` (vd. `vcu craft plan --title "..." --url https://vnexpress.net/...`).

Chạy tay không qua agent:

```bash
scripts/vcu-container.sh exec vcu script brief --topic "..." --chars cau_vang,meo_muop --scene quan_tra_da_dau_ngo
scripts/vcu-container.sh exec vcu script validate output/ep_001/script.json
scripts/vcu-container.sh exec vcu render --script output/ep_001/script.json --dry-run
scripts/vcu-container.sh exec vcu render --script output/ep_001/script.json
scripts/vcu-container.sh exec vcu lore commit --script output/ep_001/script.json --video output/ep_001/ep_001_final.mp4
scripts/vcu-container.sh exec vcu tiktok upload --video output/ep_001/ep_001_final.mp4 --caption "..." --dry-run
```

Render thật mất ~15–25 phút/video trên RTX 3060 (JoyVASA chiếm phần lớn); tắt ComfyUI trước khi render.

## Công đoạn 5: Sản xuất video bằng agy-cli (Google Antigravity)

1. Bundle đã copy skill `vcu-director` vào thư mục skill của agy-cli; bật skill trong phiên (hoặc nhắc "dùng skill
   vcu-director").
2. Kiểm tra MCP `vcu-studio` đã kết nối (SSE `http://127.0.0.1:8766/sse`).
3. Prompt chuẩn để agy-cli gọi tuần tự các tool:

```text
Dùng skill vcu-director. Sản xuất 1 tập Anh em Vườn Cừa:
1) fetch_vn_trending_news(limit=8) và chọn 1 chủ đề an toàn;
2) prepare_script_brief(topic=..., characters="cau_vang,meo_muop,ba_tam");
3) viết EpisodeScript 4 lớp đúng word_range, gọi save_and_validate_script, sửa tới khi ok;
4) đưa kịch bản cho tôi duyệt;
5) produce_episode_video(script_path=..., dry_run=false) rồi get_job_status tới khi done;
6) commit_episode_lore(script_path, video_path);
7) upload_to_tiktok(video_path, caption, hashtags, dry_run=true) — chỉ đăng thật khi tôi nói.
```

## Công đoạn 6: Theo dõi, duyệt bài & quản trị qua WebGUI

Mở `http://127.0.0.1:8765` (chạy `vcu web` trong container):

| Trang | Dùng để |
|---|---|
| `/` | Xem VRAM GPU, các job gần nhất, log render real-time |
| `/studio` | Sinh brief, dán/validate kịch bản JSON, bấm render nền |
| `/episodes` | Xem video đã render, sửa caption/hashtag, đăng TikTok (mặc định dry-run + private) |
| `/lore` | Nhân vật (đã khóa master chưa), 14 bối cảnh, sổ nợ, setup đang mở |
| `/settings` | Sửa `config.yaml`, xem kết quả doctor |
| `/docs/architecture` · `/docs/user-guide` | Đọc tài liệu ngay trên dashboard |

## Công đoạn 7: Xử lý sự cố (Troubleshooting)

| Triệu chứng | Nguyên nhân | Cách xử lý |
|---|---|---|
| `VramError ... needs 9000MB` | ComfyUI/FLUX còn giữ VRAM | `scripts/vcu-container.sh exec pkill -f main.py` (tắt ComfyUI) rồi render lại |
| `unresolvable CDI devices` | Host chưa có CDI spec NVIDIA | `sudo nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml`, rồi `vcu-container.sh rm && up` |
| `DURATION_TOO_SHORT` | Kịch bản < 61s | Thêm thoại theo `words_delta` (185–250 từ); không hạ `min_sec` |
| `CHARACTER_LOCK` / ảnh `blocked` | Nhân vật chưa khóa master, hoặc master bị sửa | Duyệt master → `vcu assets lock <id>`; master bị sửa → khôi phục từ git |
| `auth-check` báo không phải Netscape | Xuất cookie sai định dạng | Xuất lại dạng Netscape 7 cột, có `sessionid` |
| Upload kẹt Captcha | TikTok nghi bot | Xem `output/diagnostics/tiktok_error_*.png`, đăng nhập tay trên trình duyệt, xuất cookie mới |
| `Permission denied` khi mount | SELinux chặn bind mount | Script đã dùng `--security-opt=label=disable`; tạo lại container bằng `vcu-container.sh rm && up` |
| `/mcp` báo vcu-studio failed / ECONNREFUSED | MCP SSE chưa chạy hoặc container tắt | `scripts/vcu-container.sh up && scripts/vcu-container.sh mcp`, rồi `vcu mcp-doctor --url ...` |
| JoyVASA bỏ qua một câu (shot tĩnh) | Không nhận diện được mặt thú | Sinh lại keyframe rõ mặt hơn (`--only keyframes --overwrite --id <id> --location <loc>`) |
| Ảnh diễn viên lệch góc (2 góc nghiêng cùng hướng) | Kontext xoay góc yếu | Xóa file góc lỗi rồi chạy lại `--only model --id <id>` (chỉ sinh ảnh thiếu) |
