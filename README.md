# VCU Stories — Kho Kịch Bản & Lịch Sử Vũ Trụ Vườn Cừa

Nhánh `stories` là **orphan branch độc lập** tách khỏi mã nguồn `main` của `vcu-studio`. Nhánh này chỉ lưu:
- `stories/season_XX/`: trục cốt truyện `arc.md` và kịch bản JSON chuẩn `ep_XXX.json` (tất cả > 60s).
- `data/universe_state.json`: trạng thái tiến triển của vũ trụ (sổ nợ, `open_setups`, `canon_events`).
- `skills/vcu-director/SKILL.md`: skill biên kịch & tổ chức thoại (trào phúng *Số Đỏ / Chí Phèo*, kể chuyện điện ảnh).

## Episode numbering

Bảng số tập chuẩn sau khi mở rộng Season 3: [docs/episode-numbering.md](docs/episode-numbering.md).

## Cách bắt đầu sản xuất Season 2–3 (không cần đụng nhánh `main`)

```bash
# 1. Checkout riêng nhánh stories làm thư mục dữ liệu
git clone --branch stories --single-branch https://github.com/Duy-Huan/vcu-studio.git ~/Videos/vcu

# 2. Gắn container Studio (đã cài từ main v1.0.0) vào thư mục stories đó
#    (Kiểm tra trước bằng `podman-mnt ps -a` và `podman ps -a`, ưu tiên `--podman-mnt`)
scripts/vcu-container.sh --podman-mnt studio build --output ~/Videos/vcu
scripts/vcu-container.sh --podman-mnt studio claude   # hoặc agy · codex
```

## Flow MCP Hands-On cho AI Agent

1. Đọc tài nguyên canon & state: `vcu://bible/characters`, `vcu://bible/locations`, `vcu://state/lore`, `vcu://config/current`.
2. Săn tin & phân tích: `fetch_vn_trending_news` → `analyze_news_for_satire` → `plan_episode_story` → `get_dialogue_guide`.
3. Viết `EpisodeScript` (61–90s, ~190–220 từ, tối đa 4 nhân vật/cảnh; đọc `skills/vcu-director/SKILL.md`).
4. Kiểm định & lưu: `review_script_craft` (≥ 70) → `save_and_validate_script`.
5. Render & theo dõi: `produce_episode_video` → `get_job_status` (không chạy 2 job GPU cùng lúc).
6. Cập nhật canon & xuất bản: `commit_episode_lore` (chặn ≤ 60s) → `upload_to_tiktok` (mặc định `private`, `--dry-run`, nhãn AI).
7. Lưu lịch sử: chép `output/ep_XXX/script.json` vào `stories/season_XX/ep_XXX.json` rồi `git commit && git push origin stories`.
