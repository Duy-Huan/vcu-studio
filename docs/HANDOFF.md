# Bàn giao cho agent kế tiếp (2026-11-29, ~10:40 giờ VN)

Đọc theo thứ tự: [AGENT.md](../AGENT.md) (luật cứng) → file này → [ROADMAP.md](ROADMAP.md) →
[architecture.md](architecture.md) (flow + mô hình) → `skills/`.

## Yêu cầu của người dùng (bắt buộc)
- Trả lời tiếng Việt. Người dùng tiết kiệm token và thời gian: **kiểm tra chắc chắn rồi mới chạy việc tốn GPU/tải file**;
  thử 1 mẫu và xem bằng mắt trước khi chạy hàng loạt.
- Khi yêu cầu đổi, **dừng ngay** mọi job nền đang làm theo yêu cầu cũ.
- Sitcom: **cả dàn nhân vật chung một khung hình**, ngồi nói chuyện, máy gần như đứng yên; chỉ người nói mấp máy miệng,
  người nghe biểu cảm khác nhau; video phải chuyển động thật. Cảnh hành động được phép đổi góc máy.
- Kể chuyện điện ảnh, không viết kiểu logic máy móc (mục riêng trong skill `vcu-director`).
- Châm biếm xã hội từ tin thời sự **chính thống**, không bịa số liệu. Cốt truyện: [story/season1-main-arc.md](story/season1-main-arc.md).
- Giọng: edge_tts, chỉ cần phân biệt được nhân vật. Không dùng giọng người thật chưa đồng ý (đã loại Bud500).
- Ảnh tham khảo của bên thứ ba: không commit, không đưa vào video, không img2img. Không commit `output/`. TikTok mặc định private.
- Không tự lock/unlock nhân vật.

## Môi trường
- `vcu-studio-dev` (dev, mount repo) và `vcu-studio` (sản xuất, `Containerfile.studio`). Kho: `podman-mnt`.
- Mọi lệnh dev: `scripts/vcu-container.sh exec|ci`. TDD, coverage 100%, ruff, mypy strict.
- Nhánh `dev` (đã đổi tên từ `claude/clever-faraday-ay1h8o`). `git fetch` + `pull --ff-only` trước khi làm.
- `agy` cài bằng `curl -fsSL https://antigravity.google/cli/install.sh | bash` (trong studio đã cài sẵn). `agy` đọc MCP ở
  `~/.gemini/config/mcp_config.json`.
- Studio chưa cài cho người dùng (bản thử đã gỡ): `scripts/vcu-container.sh --podman-mnt studio build --output <thư mục trống>`.
  Đăng nhập agent trong studio chưa được thử.

## Trạng thái
| Việc | Trạng thái |
|---|---|
| Bộ diễn viên AI, bối cảnh, biển cổng | Xong, đã commit |
| Góc máy Qwen quán trà đá | Người dùng đồng ý ("ổn đó"). Còn lệch: `reverse` gần như lật gương, `medium` ra góc trên cao |
| Góc máy 14 bối cảnh (70 ảnh) | Xong, đã commit & **chốt giữ nguyên** làm tư liệu bối cảnh fix cứng (không sinh lại) |
| Khung cả nhóm tập 1 (Phantom) | Đã chốt từ `output/trial/stage_fixed.png` → `assets/stages/quan_tra_da_dau_ngo/cau_vang-meo_muop-ba_tam.png` (480x832, engine dùng nguyên) |
| InfiniteTalk | Đoạn 5s demo `output/trial/thu_thoai_moi.mp4` đã được người dùng đánh giá khá ổn. Cảnh `beat` chưa thử GPU. Đã sửa: TTS online không đòi VRAM; edge_tts thử lại 6 lần |
| Tập 1 hoàn chỉnh bằng video AI | Chưa viết kịch bản chính thức & chưa render (ước tính 3–4 giờ) |

## Việc tiếp theo (theo thứ tự)
1. Viết kịch bản tập 1 theo quy tắc điện ảnh (thêm `reactions`, `beat`, `sources`, `fact_basis`; qua
   `review_script_craft` ≥ 70 và cổng 61–90s) → người dùng duyệt. `tests/fixtures/sample_ep01.json` chỉ là mẫu test.
2. Render tập 1 (`vcu render --script ...`, cần ComfyUI; chạy lại sẽ dùng tiếp clip đã xong), kiểm tra ≥ 61s.
3. Mở PR `dev` → `main` và phát hành v1.0.0 (`scripts/release.sh`) — hỏi người dùng trước khi merge.

## Giới hạn đã biết
- Phantom tối đa 4 ảnh tham chiếu → tối đa 4 nhân vật/cảnh (`CAST_TOO_LARGE`); crossover 10 nhân vật chưa làm được.
- Không có kiểm tra tự động "đủ người trong khung"; phải xem bằng mắt.
- Không chạy hai việc GPU cùng lúc (ảnh có timeout 30 phút khi phải xếp hàng).
- Giấy phép: Qwen + LoRA đổi góc Apache-2.0; trọng số FLUX.1-dev/Kontext phi thương mại; mô hình video cần đọc lại trước
  khi kiếm tiền.
