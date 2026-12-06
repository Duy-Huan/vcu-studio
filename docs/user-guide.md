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

## Công đoạn 1: Khởi tạo hạ tầng & cài MCP server

**Yêu cầu máy:**

| Thành phần | Cần có |
|---|---|
| Hệ điều hành | Linux có `podman` (rootless), `git`, `python3` (chỉ để chạy installer) |
| GPU | NVIDIA từ 12 GB VRAM (đã chạy trên RTX 3060), driver và CDI (`sudo nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml`) |
| RAM | khoảng 32 GB (mô hình video được nạp luân phiên giữa RAM và GPU) |
| Ổ đĩa của kho đã chọn | trống ít nhất **200 GB**: image khoảng 25 GB, mô hình của flow chính khoảng 112 GB |
| Mạng | tải image và mô hình lần đầu; render dùng edge_tts (dịch vụ online) |

Không cài Python package, PyTorch hay thư viện GPU nào lên host.

**Bước 1.0 — Chọn kho lưu** (nơi chứa image và volume mô hình):

| Tùy chọn | Dữ liệu nằm ở | Dùng khi |
|---|---|---|
| `--podman` | kho mặc định của podman (rootless: `~/.local/share/containers/storage`) | ổ chứa `/home` đủ rộng |
| `--podman-mnt` | thư mục `graphroot` do bạn đặt, trên bất kỳ ổ nào | muốn để dữ liệu lớn ở ổ khác |

`podman-mnt` là một lệnh bọc `podman`, tạo một lần. Ví dụ, thay `/mnt/DATA` bằng điểm mount của bạn:

```toml
# ~/.config/containers/storage-mnt.conf
[storage]
driver = "overlay"
runroot = "/run/user/1000/containers-mnt"   # 1000 = kết quả `id -u`
graphroot = "/mnt/DATA/podman-repos/data"
```

```bash
#!/usr/bin/env bash
# ~/.local/bin/podman-mnt   (rồi: chmod +x ~/.local/bin/podman-mnt)
set -euo pipefail
mountpoint -q /mnt/DATA || { echo "[ERROR] /mnt/DATA chưa mount, dừng để không ghi nhầm vào ổ hệ thống" >&2; exit 1; }
export CONTAINERS_STORAGE_CONF="$HOME/.config/containers/storage-mnt.conf"
exec /usr/bin/podman "$@"
```

- Không ghi tùy chọn: dùng `podman-mnt` nếu máy đã cài (trong `PATH` hoặc `~/.local/bin`), không thì `podman`.
  Có thể đặt biến `VCU_PODMAN=podman|podman-mnt`.
- Mỗi kho có image, container và volume mô hình **riêng**; chỉ chạy container `vcu-studio` ở một kho tại một thời điểm
  (hai bên dùng chung cổng 8765 và 8188).
- Chọn `--podman-mnt` khi chưa cài, hoặc ổ chưa mount: lệnh báo lỗi, không tự ghi sang kho khác.

**Bước 1.1 — Dựng image công cụ và tải mô hình** (container `vcu-studio-dev`, mount repo, dùng để phát triển):

```bash
git fetch --all --prune && git pull --ff-only        # luôn đồng bộ trước khi làm
scripts/vcu-container.sh --podman-mnt build          # image + mô hình của flow chính (hoặc --podman)
scripts/vcu-container.sh --podman-mnt up             # tạo/bật container, gắn GPU
scripts/vcu-container.sh exec vcu doctor             # GPU, FFmpeg NVENC, Playwright, config
scripts/vcu-container.sh comfyui                     # ComfyUI (cần cho sinh ảnh và video)
scripts/vcu-container.sh web                         # WebGUI: http://127.0.0.1:8765
```

- `build` lâu ở lần đầu. Chỉ dựng image: `VCU_SKIP_MODELS=1`. Tải mô hình riêng: `scripts/vcu-container.sh models flow`
  (chạy lại được: file đã có thì bỏ qua, file tải dở được tải tiếp). Danh sách mô hình: [architecture.md](architecture.md).
- Mô hình bị giới hạn truy cập trên Hugging Face thì đặt `HF_TOKEN` trước khi chạy.

Không có GPU? `up` báo lệnh sửa CDI và chạy CPU — chỉ đủ cho `--dry-run`.

**Bước 1.2 — Cài studio (nơi bạn làm video bằng agent):**

```bash
scripts/vcu-container.sh --podman-mnt studio build --output /đường/dẫn/thư-mục-video
```

- `--output` **bắt buộc**: thư mục trên host nhận video thành phẩm, do bạn chọn. Đây là **đường dẫn host duy nhất**
  studio nhìn thấy. Muốn đổi thư mục thì chạy lại lệnh `studio build`.
  Phải là **thư mục trống** (hoặc thư mục studio đã dùng): studio nhận quyền sở hữu nó (một tài khoản phụ không có
  quyền gì khác trên host), còn tài khoản của bạn vẫn đọc, ghi, xóa được nhờ ACL (cần `setfacl`, ổ hỗ trợ ACL, không
  dùng được ổ NTFS/exFAT). Trả lại quyền sở hữu: `podman-mnt unshare chown -R 0:0 <thư mục>` (hoặc `podman unshare`).
- Lệnh dựng image `vcu-studio-app` (từ image công cụ, thêm Claude CLI, Antigravity CLI `agy`, Codex và mã nguồn),
  tải mô hình còn thiếu, rồi tạo container `vcu-studio`.
- Tách biệt: agent chạy bằng user thường `studio`, không thấy repo, home hay cấu hình agent của host. Mã nguồn nằm sẵn
  trong image. Volume riêng: `vcu-studio-home` (đăng nhập, lịch sử agent), `vcu-studio-project` (cốt truyện, asset);
  volume mô hình được mount **chỉ đọc**. Đây là tách biệt ở mức container (chung nhân hệ điều hành và GPU, SELinux
  label đang tắt để dùng GPU), không phải máy ảo.
- MCP `vcu-studio`, skill `vcu-director` và `/vcu-episode` được cấu hình sẵn trong container mỗi lần khởi động
  (Codex chỉ nhận MCP).

**Bước 1.3 — Dùng agent trong studio:**

```bash
scripts/vcu-container.sh studio claude     # hoặc: studio agy · studio codex
scripts/vcu-container.sh studio shell      # vd. kiểm tra: vcu mcp-doctor
scripts/vcu-container.sh studio web        # WebGUI: http://127.0.0.1:8775
```

Lần đầu mỗi agent sẽ yêu cầu đăng nhập; thông tin đăng nhập chỉ lưu trong volume `vcu-studio-home`. Chỉ có một GPU:
đừng render ở studio và container dev cùng lúc.

**Bước 1.4 — Cập nhật, chuyển kho, gỡ cài đặt:**

| Việc | Lệnh |
|---|---|
| Cập nhật code cho studio | `git pull --ff-only` rồi `scripts/vcu-container.sh studio build --output <thư mục>` (giữ đăng nhập và cốt truyện). Asset đã có trong volume không bị ghi đè |
| Đổi thư viện trong `pyproject.toml` | `scripts/vcu-container.sh rm && scripts/vcu-container.sh build && scripts/vcu-container.sh up` |
| Tắt / xóa container (giữ image và mô hình) | `scripts/vcu-container.sh down` / `rm` |
| Gỡ studio | `scripts/vcu-container.sh studio rm` (volume còn; xóa hẳn bằng `podman volume rm vcu-studio-home vcu-studio-project`) |

Chuyển từ `podman` sang `podman-mnt` mà **không tải lại mô hình** (làm đúng thứ tự, chỉ xóa bản cũ sau khi đối chiếu):

```bash
podman stop vcu-studio-dev
podman-mnt volume create vcu-studio-cache
podman volume export vcu-studio-cache | podman-mnt volume import vcu-studio-cache -
# đối chiếu: chạy lệnh này ở cả hai kho, kết quả phải giống hệt nhau
M=$(podman volume inspect vcu-studio-cache --format '{{.Mountpoint}}')
podman unshare sh -c "cd $M/vcu-models && find . -name '*.safetensors' -print0 | sort -z | xargs -0 sha256sum"
# khi đã khớp:
podman rm vcu-studio-dev && podman volume rm vcu-studio-cache && podman rmi vcu-studio:latest
scripts/vcu-container.sh --podman-mnt build && scripts/vcu-container.sh --podman-mnt up
scripts/vcu-container.sh --podman-mnt studio build --output <thư mục>
```

## Công đoạn 2: Nạp World Bible & chuẩn bị diễn viên AI / bối cảnh

**2.1 — Nạp canon** (10 nhân vật, 14 bối cảnh, 3 phase) từ proposal:

```bash
scripts/vcu-container.sh exec vcu init --from-html proposal-vu-tru-xom-lang.html
```

`--force` dựng lại `world_bible.json` từ HTML và **ghi đè** cấu hình giọng đã chỉnh tay — chỉ dùng khi cố ý.

**2.2 — Model ảnh và ComfyUI:**

```bash
scripts/vcu-container.sh models flow       # mọi mô hình của flow chính (build tự chạy; xem architecture.md)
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

### Nhà máy phim: chạy tự động và theo dõi (`vcu factory`)

> **Bản 1.12:** `vcu factory preflight` (kiểm tra kịch bản trước khi tốn GPU), cảnh báo (`data/factory_alerts.jsonl`, webhook `alert_webhook` trong cấu hình nhà máy), `scripts/factory-watch.sh` tự dựng lại nhà máy khi chết, `scripts/factory-reviewer.py` (AI xem storyboard qua MCP; bật `review_boards`), đóng phiên Colab rảnh (`colab_idle_close_sec`), dự phòng GPU (`colab_fallback`), ngân sách ngày (`colab_daily_budget`), trạng thái Drive từ `scripts/drive-sync.sh --watch`.


Nhà máy (`factory/`) thay cho việc ngồi chat từng bước: nó tự **vẽ storyboard → render → kiểm tra chất lượng → chép Drive → ghi
lore**, theo đúng thứ tự tập, trên **GPU máy và một phiên Colab chạy song song** (GPU máy vẽ storyboard liên tục, Colab render
tập đã sẵn sàng và vẽ storyboard khi rảnh). Kịch bản lấy từ nhánh `origin/stories`, mỗi shot được dựng sẵn từ lời và hành động.

```
scripts/factory-up.sh --web                     # bật nhà máy + dashboard (chạy lại nhiều lần cũng được)
scripts/vcu-container.sh exec vcu factory status  # xem nhanh trên terminal
```

Dashboard: **http://127.0.0.1:8765/factory** (tự làm mới mỗi 5 giây), chạy trong container (`scripts/vcu-container.sh web`, cổng 8765
đã mở ra máy): hai làn GPU, đơn vị Colab còn lại, tiến độ từng mùa, hàng đợi 36 tập kế tiếp, sự kiện gần đây.

**Làm mọi việc bằng nút bấm**
- **Dựng phim:** *Dựng cả mùa*, *Dựng tới tập N*, hoặc tick các tập trong hàng đợi rồi *Dựng các tập đã chọn* (tối đa 12 tập mỗi lần,
  chọn chạy trên GPU máy, Colab hay tự chọn). Tập được xếp trước các tập khác theo thứ tự bấm; *Bỏ khỏi đơn* để hủy.
- **Xem trước khi tốn GPU:** nút *Xem* mở bốn tab: *Kịch bản* (thoại, hành động, số thứ tự dòng), *Storyboard* (ảnh contact sheet),
  *Khung QC* (khung hình từng clip, clip bị gắn cờ), *Lịch sử* (ai đã làm gì với tập này). Shot vẽ hỏng thì bấm *vẽ lại shot*
  ở dòng đó (tối đa 3 lần mỗi shot, các shot khác giữ nguyên); *Giữ lại / Cho chạy tiếp / Duyệt* cho cả tập.
- **Cài đặt làn:** bật tắt GPU máy và Colab, chọn GPU Colab (T4/L4/A100), ngưỡng đơn vị tối thiểu (dưới ngưỡng nhà máy tự dừng làn
  Colab và đóng phiên), bắt buộc duyệt storyboard, giới hạn tập; *Đóng phiên Colab* khi muốn ngừng tốn đơn vị.

**Kết nối Colab giống trang Colab web:** thẻ *Kết nối Colab* có ô chọn GPU (T4/L4/G4/A100/H100) và nút **Kết nối**. Bấm xong
bạn thấy ba bước chạy như Colab web (gửi yêu cầu, chờ Google cấp GPU, kiểm tra GPU), đồng hồ chờ, và dòng giải thích đang chờ gì
(ví dụ "Google chưa có A100 rảnh (503), thử lại sau 20 giây, lần 3/40"). Khi xong hiện **Đã kết nối: tên GPU + VRAM** (xanh) hoặc lý do
thất bại (đỏ: không có quyền GPU đó, đạt giới hạn phiên, hết số lần thử). Phiên này mang đúng tên mà nhà máy render, nên tập kế
tiếp dùng luôn; nút **Ngắt kết nối** đóng phiên để ngừng tốn đơn vị. Từ chối khi số dư dưới ngưỡng tối thiểu.

**Bảng đơn vị tính toán:** số dư, tốc độ tốn mỗi giờ, biểu đồ số dư 24 giờ, đã dùng 24 giờ, còn chạy được bao nhiêu giờ và
làm được bao nhiêu tập (chi phí mỗi tập được đo từ số tập đã chốt, mặc định 7 đơn vị), cùng ngưỡng tự dừng.

**Cho AI vận hành thay bạn (MCP qua HTTP):** nhà máy mở `http://127.0.0.1:8765/mcp` (streamable HTTP, chỉ nghe trên máy của bạn)
và đòi `Authorization: Bearer <token>`. Mục *Kết nối AI* trên dashboard (hoặc `vcu factory token`) hiện token và lệnh dán sẵn:
Claude Code `claude mcp add --transport http vcu-factory <url> --header "Authorization: Bearer <token>"`; Antigravity thêm
`serverUrl` + `headers` vào `~/.gemini/config/mcp_config.json`; Codex thêm `[mcp_servers.vcu-factory]` với `url` và
`bearer_token_env_var` vào `~/.codex/config.toml`. Rồi bảo AI dùng prompt `vcu_run_factory`. Đã kiểm chứng thật với cả Claude Code và Antigravity (`agy mcp add --header "Authorization: Bearer <token>" vcu-factory http://127.0.0.1:8765/mcp`).
Khi chạy không tương tác (`agy -p ...`), Antigravity tự từ chối công cụ MCP vì không hỏi được quyền: thêm quy tắc cho từng công cụ cần dùng vào `permissions.allow`, ví dụ
`--settings '{"permissions":{"allow":["mcp(vcu-factory/factory_status)","mcp(vcu-factory/factory_produce)"]}}'` (dạng `mcp(<máy chủ>/<công cụ>)`; `mcp(vcu-factory)` hay `mcp(vcu-factory:*)` không đủ). AI có 21 công cụ: xem trạng thái, **kết nối Colab và đọc đơn vị**,
kịch bản, **ảnh storyboard và khung QC** (để tự soi chất lượng), dựng tập/mùa, duyệt, giữ/thả, vẽ lại shot, đổi cài đặt, đóng phiên
Colab. AI **không có** công cụ đăng TikTok, khóa/mở khóa nhân vật, sửa nhánh `stories` hay xóa dữ liệu. Mọi thao tác ghi ở
`data/factory_audit.jsonl` (hiện ở dashboard, `vcu factory audit`). *Đổi token* một nút khi nghi bị lộ.

- **Gán thư mục `output`:** nhà máy đọc tiến độ từ chính các thư mục `output/ep_NNN/` của dự án (`VCU_HOME`, mặc định thư mục hiện
  tại): có `script.json` → có storyboard → số clip → file `_final.mp4` → `data/universe_state.json`. Trỏ `VCU_HOME` sang một dự án
  khác (hoặc chép thư mục `output/` có sẵn vào) là nhà máy tiếp tục từ chỗ đó, không dựng lại thứ đã có.
- **Chất lượng:** sau khi render, `vcu qc` chạy và cổng chất lượng (`factory.qc_max_*`) kiểm tra thời lượng 61-120 giây, clip hỏng
  (đen, đứng hình) và số clip cần xem. Tập không đạt bị **giữ lại** (`.hold`), chưa chép Drive, chưa ghi lore, và hiện đỏ trên
  dashboard kèm lý do; các tập sau vẫn tiếp tục dựng. Xem xong thì bấm **Cho chạy tiếp** (hoặc `vcu factory release N`).
  Muốn tự duyệt storyboard trước khi tốn GPU: đặt `factory.review_boards: true` rồi `vcu factory approve N`.
- **Tự xử lý lỗi quen:** lệnh Colab treo (giới hạn thời gian thực), 503 khi xin GPU (thử lại), phiên Colab chết (xin lại, tập đang
  chạy xếp lại hàng, clip đã xong được dùng lại), file video chưa ghi xong (chờ `settle_sec`). Một việc lỗi `max_tries` lần thì
  tập bị giữ để người xem.
- **Cấu hình** (`config.yaml`, mục `factory:`): `last_episode`, `local`, `colab`, `colab_gpu` (T4/L4/A100), `colab_session`,
  `drive_dir` (chép `season_NN/episode_NNN.mp4`), `board_ahead`, `max_tries`, `qc_max_problem_clips`, `qc_max_warning_clips`.
- **Lệnh:** `vcu factory run|status|pause|resume|produce|cancel|retake|set|token|audit|approve N|release N|hold N "lý do"`.
- **Tự khởi động:** `scripts/factory-up.sh --web` an toàn khi gọi lại. Chạy lúc đăng nhập/khởi động bằng systemd user:
  chép `scripts/vcu-factory.service` vào `~/.config/systemd/user/`, sửa `WorkingDirectory`, rồi
  `systemctl --user enable --now vcu-factory` (thêm `loginctl enable-linger $USER` để chạy cả khi chưa đăng nhập). Hoặc cron:
  `@reboot /đường/dẫn/scripts/factory-up.sh --web`.
- **Giới hạn cần biết:** nhà máy không có người trong vòng lặp, nên lỗi lạ (ví dụ model vẽ nhân vật sai hình mà QC không bắt được)
  vẫn lọt qua; cần xem lướt các tập trên dashboard. Colab tự cắt phiên sau khoảng 24 giờ và có lúc từ chối cấp GPU (503); khi hết
  đơn vị chỉ còn GPU máy. Nhà máy tự đăng TikTok khi bật `tiktok_auto` (cần `data/tiktok_cookies.txt`; mặc định riêng tư, công khai khi bật `tiktok_public`; luôn bật nhãn AI).

### Phim cốt truyện: storyboard trước, render sau, soát lỗi

Mỗi câu thoại và `beat` khai báo một `shot`: `characters` (1–3, theo thứ tự trái → phải), `staging` (tiếng Anh, tả hành
động), `framing` (`wide|two_shot|medium|close_up|over_shoulder`), `location`/`angle` tùy chọn, `take`.

```bash
scripts/vcu-container.sh exec vcu storyboard --script output/ep_002/script.json --out-dir output/ep_002
# xem output/ep_002/storyboard/storyboard.png; shot sai: sửa staging, tăng take, chạy lại
scripts/vcu-container.sh exec vcu render --script output/ep_002/script.json --out-dir output/ep_002
scripts/vcu-container.sh exec vcu qc --out-dir output/ep_002   # chạy được cả khi đang render
```

- Video thật dựng bằng ComfyUI trên RTX 3060 mất khoảng 17–22 phút cho mỗi đoạn thoại, cả tập vài giờ.
- Dựng tiếp bản dở: `vcu stage lipsync` rồi `vcu stage edit` (giữ audio cũ nên dùng lại clip đã xong).
- Clip bị loại được in ngay (`RENDER rejected ...`) và ghi vào `render_status.jsonl`; cùng một lỗi chất lượng hai lần
  liền thì dừng sớm.
- `vcu qc` không tốn token: loại clip đen, thiếu độ dài, video mất tiếng; gắn cờ clip đứng hình, giật, lệch màu; mỗi
  clip có một dải khung ở `qc/<clip>.png`. Công cụ **không phát hiện chắc việc nhân vật bị sai hình**, vẫn phải xem lại.

### Google Colab (render thêm bằng GPU đám mây)

Image đã có `google-colab-cli` 0.8.0, chạy qua `vcu-colab`. Đăng nhập một lần, trong terminal của bạn:

```bash
scripts/vcu-container.sh exec vcu-colab usage   # in ra đường link; đăng nhập Google rồi dán mã vào
```

- Token được cấp các quyền CLI yêu cầu, gồm `cloud-platform` (toàn bộ tài nguyên Google Cloud của tài khoản). Container
  không có keyring nên token là **file văn bản thường**, chỉ chủ sở hữu đọc được, trong `/root/.cache/vcu-colab` (volume
  cache, không nằm trong repo). Gỡ bằng `vcu-colab logout`.
- Cần gói có đơn vị tính toán còn dương (Google AI Pro hoặc Colab Pro) để dùng điều khiển từ xa; xem
  [FAQ của Colab](https://research.google.com/colaboratory/faq.html). Không dùng nhiều tài khoản để lách giới hạn.

### Poster mùa cho intro (`vcu poster`)

```bash
scripts/vcu-container.sh exec vcu poster --season season_02 --copy-to /mnt/gdrive/10_tiktok/anhemvuoncua/season_02/poster
```

- Danh sách poster của mùa nằm ở `data/posters/season_NN.json` (3-4 poster; mỗi poster: bối cảnh, 2-4 nhân vật, bộ đồ
  `outfit` tùy chọn, hành động). Ảnh vẽ kiểu màn hình tải GTA từ master đã khóa và ảnh bối cảnh thật, không có chữ (tiêu
  đề mùa ghép sau).
- Kết quả: `output/posters/season_NN/season_NN_<tên>.png`; `--copy-to` chép thêm sang thư mục khác (Drive). Poster đã có
  không bao giờ bị vẽ lại; muốn vẽ lại thì xóa file đó. Chạy khi GPU rảnh, không chạy cùng lúc với render.

### Render nhiều tập song song (`vcu farm`)

```bash
# mỗi thư mục tên ep_NNN, có script.json và storyboard đã duyệt
scripts/vcu-container.sh exec vcu farm output/ep_003 output/ep_004 output/ep_005 --mode parallel --plan  # chỉ kiểm tra
scripts/vcu-container.sh exec vcu farm output/ep_003 output/ep_004 output/ep_005 --mode parallel
```

| `--mode` | Chạy trên |
|---|---|
| `gpu` (mặc định) | chỉ GPU máy bạn (cần ComfyUI đang chạy) |
| `colab` | chỉ Colab; `--colab-workers N` phiên cùng lúc, `--colab-gpu T4\|L4\|G4\|A100\|H100` |
| `parallel` | GPU máy bạn **và** các phiên Colab |

- Một hàng đợi chung theo thứ tự tập: lượt đầu chia xen kẽ (tập đầu cho GPU máy, tập kế cho Colab), sau đó máy nào rảnh
  nhận tập tiếp theo. Mọi file (giọng, clip, video cuối, báo cáo QC) nằm trong thư mục `ep_NNN` ở máy bạn.
- Chỉ lệnh dựng ảnh/video chạy trên Colab; TTS, Whisper (CPU) và ghép video (x264, CPU) chạy ở máy bạn.
- Mọi tập được kiểm tra **trước** khi thuê GPU; tập sau được kiểm tra như thể tập trước đã vào cốt truyện (file trạng
  thái không đổi). Sau khi duyệt video vẫn phải chạy `vcu lore commit` theo thứ tự.
- Colab mất phiên hoặc GPU máy thiếu VRAM: worker đó bị loại, tập quay lại đầu hàng đợi và dùng lại clip đã xong. Tập
  lỗi vì lý do khác được thử lại một lần. Tiến độ: `output/farm_report.json`. Tập đã render được bỏ qua (`--force`).
- Phiên Colab được tắt khi farm kết thúc hoặc bị Ctrl-C. Nếu thấy cảnh báo không tắt được, chạy
  `vcu-colab sessions` rồi `vcu-colab stop -s <tên>` để khỏi tốn đơn vị tính toán. Nếu tiến trình bị kill cứng hoặc
  máy tắt đột ngột, cũng phải kiểm tra bằng hai lệnh này.
- Mỗi phiên mới cài ComfyUI và tải model mà việc đó cần (hàng chục GB) ở đoạn đầu tiên.
- **Trạng thái:** phần chạy với Colab thật chưa được nghiệm thu (cần đăng nhập). Hãy thử một tập với `--mode colab` và
  theo dõi `vcu-colab usage` trước khi chạy cả loạt.


## Công đoạn 5: Sản xuất video bằng agy-cli (Google Antigravity)

1. Studio đã có sẵn skill `vcu-director` cho agy-cli; bật skill trong phiên (hoặc nhắc "dùng skill
   vcu-director").
2. Kiểm tra MCP `vcu-studio` đã kết nối.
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
| `/mcp` báo vcu-studio failed | Image chưa build trong kho đã chọn, hoặc ổ của `podman-mnt` chưa mount | `scripts/vcu-container.sh up`, rồi `scripts/vcu-container.sh studio shell` → `vcu mcp-doctor`; cần thì chạy lại `studio build` |
| JoyVASA bỏ qua một câu (shot tĩnh) | Không nhận diện được mặt thú | Sinh lại keyframe rõ mặt hơn (`--only keyframes --overwrite --id <id> --location <loc>`) |
| Ảnh diễn viên lệch góc (2 góc nghiêng cùng hướng) | Kontext xoay góc yếu | Xóa file góc lỗi rồi chạy lại `--only model --id <id>` (chỉ sinh ảnh thiếu) |

