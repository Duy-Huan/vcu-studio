# VCU Studio

Xưởng dựng video cho kênh TikTok **Anh em Vườn Cừa**: phim cốt truyện 3D châm biếm thời sự, mọi video dài **61–90 giây**, chạy hoàn
toàn trong container `vcu-studio` (Podman + GPU NVIDIA).

## 1. Cài đặt nhanh & Quy tắc Container

Trước khi build hoặc dựng container, luôn kiểm tra môi trường sẵn có bằng `podman-mnt ps -a` và `podman ps -a` (ưu tiên
`podman-mnt` vì lưu dữ liệu trên ổ mount `/mnt/nvme1n1p1`, không build lại nếu đã tồn tại):

```bash
# 1. Cài bản Studio sản xuất từ nhánh main (chỉ định thư mục dữ liệu/output riêng)
scripts/vcu-container.sh --podman-mnt studio build --output ~/Videos/vcu   # hoặc --podman (~200 GB trống)

# 2. Mở agent bên trong container Studio (tự kết nối MCP stdio cục bộ)
scripts/vcu-container.sh --podman-mnt studio claude                        # hoặc agy · codex
```

Claude CLI, Antigravity CLI, Codex và MCP server `vcu-studio` đều chạy **bên trong** container `vcu-studio`, tách khỏi
máy host. Video thành phẩm, kịch bản và trạng thái vũ trụ (`universe_state.json`) nằm trong thư mục bạn truyền ở
`--output`. Container phát triển là `vcu-studio-dev`.

## 2. Mô hình 3 nhánh Git (`main` / `dev` / `stories`)

Dự án tách bạch hoàn toàn **mã nguồn công cụ** khỏi **lịch sử câu chuyện từng mùa**:

| Nhánh | Vai trò | Quy tắc cập nhật |
|---|---|---|
| `main` | Bản phát hành ổn định gắn tag `vX.Y.Z` (code, container, assets gốc, docs) | Đóng băng sau release; chỉ merge từ `dev` khi phát hành bản mới |
| `dev` | Nhánh tích hợp tính năng / sửa lỗi công cụ | Phát triển theo TDD (100% coverage), PR vào `main` |
| `stories` | **Orphan branch độc lập** chứa kịch bản các mùa (`stories/season_XX/`), lịch sử tiến triển `data/universe_state.json`, và skill biên kịch (`skills/vcu-director/SKILL.md`) | Commit/push độc lập mỗi khi sản xuất Season 2, Season 3… — **không chạm vào `main`** |

### Cách dùng cho Season 2–3 trở đi (không đụng `main`)

```bash
# Checkout riêng nhánh stories vào thư mục làm việc của bạn
git clone --branch stories --single-branch https://github.com/Duy-Huan/vcu-studio.git ~/Videos/vcu

# Gắn container Studio (build từ main) vào thư mục stories đó
scripts/vcu-container.sh --podman-mnt studio build --output ~/Videos/vcu
scripts/vcu-container.sh --podman-mnt studio claude   # hoặc agy · codex
```

Sau mỗi tập hoặc mỗi mùa mới, agent/người dùng chỉ `git commit && git push origin stories` ngay trong thư mục dữ liệu
(`output/**/*.mp4`, `*.wav`, `tmp/`, `data/jobs.db` đã được `.gitignore` sẵn).

## 3. Flow MCP Hands-On cho AI Agent (sản xuất 1 tập hoàn chỉnh)

Trong container Studio, MCP server (`vcu mcp` qua stdio) đã được nối sẵn cho Claude / Antigravity / Codex. Một agent mới
chỉ cần chạy đúng trình tự 10 bước sau để làm tập mới:

1. **Đọc trạng thái vũ trụ (Resources):**
   `vcu://bible/characters` · `vcu://bible/locations` · `vcu://state/lore` · `vcu://config/current`
2. **Săn tin thời sự chính thống:**
   `fetch_vn_trending_news(limit=15)` — chỉ trả về báo chính thống VN, tự lọc chủ đề cấm.
3. **Phân tích góc châm biếm:**
   `analyze_news_for_satire(title, url, summary)` — bóc hiện tượng xã hội & dàn cast gợi ý.
4. **Lập dàn ý 4 lớp & lấy hướng dẫn giọng:**
   `plan_episode_story(title, url, summary, angle, characters, scene_id)` và `get_dialogue_guide(characters)`.
   *(Tối đa 4 nhân vật/cảnh; lưu `output/ep_XXX/story_plan.json`.)*
5. **Viết kịch bản JSON (`EpisodeScript`):**
   - Thời lượng bắt buộc **61–90s** (mục tiêu 68–78s, ~190–220 từ thoại).
   - Phong cách: **hài hước + trào phúng trực diện kiểu *Số Đỏ / Chí Phèo*** (tự vả, ăn ngay trong 2 giây, không ẩn ý vòng vo cho video ngắn), bám trend thời sự & đời sống làng Vườn Cừa.
   - Đủ `sources`, `fact_basis`, `reactions` (tiếng Anh cho người nghe), `beat` (2–6s); **mỗi câu thoại và `beat` có `shot`** (nhân vật trong khung, `staging`, `framing`, `location`/`angle` tùy chọn) — chuyển cảnh theo nội dung tập, không ép số lần; chạy `vcu storyboard` để duyệt ảnh mở đầu từng shot trước khi render, `vcu qc --out-dir ...` để soát clip lỗi; trả `open_setup` cũ và cài `new_setup` ở Post-Credit.
6. **Chấm điểm nghệ thuật (cổng ≥ 70):**
   `review_script_craft(script_json)` — sửa theo `hint` nếu chưa đạt.
7. **Kiểm tra luật > 60s & lưu kịch bản:**
   `save_and_validate_script(script_json)` → xuất `output/ep_XXX/script.json`.
8. **Render video nền & theo dõi tiến độ:**
   `produce_episode_video(script_path, dry_run=false)` → nhận `job_id`, theo dõi bằng `get_job_status(job_id)`.
   *(Trên RTX 3060 12GB mất ~3.5–4 giờ/tập; không chạy 2 job GPU song song; cổng `ffprobe` tự kiểm ≥ 61s.)*
9. **Đưa tập vào lịch sử vũ trụ (Canon):**
   `commit_episode_lore(script_path, video_path)` — cập nhật `data/universe_state.json` (từ chối video ≤ 60s).
10. **Xuất bản an toàn lên TikTok:**
    `upload_to_tiktok(video_path, caption, hashtags, visibility="private", dry_run=true)` — mặc định `private`, luôn bật nhãn AI; chỉ `public` khi truyền tường minh `allow_public=true`.

## 4. Tài liệu

- [Hướng dẫn sử dụng](docs/user-guide.md) — yêu cầu máy, chọn kho, cài đặt, chuyển kho, gỡ cài đặt, quy trình làm tập.
- [Kiến trúc](docs/architecture.md) — flow chính end-to-end và danh sách mô hình.
- [Lộ trình](docs/ROADMAP.md) · [Cốt truyện mùa 1](docs/story/season1-main-arc.md) · [Luật phát triển](AGENT.md)
