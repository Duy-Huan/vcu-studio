---
name: vcu-director
description: Đạo diễn nội dung kênh Anh em Vườn Cừa (làng sinh thái Vườn Cừa, Tam Kỳ, Quảng Nam) - viết kịch bản châm biếm 4 lớp liên kết như vũ trụ điện ảnh, luôn dài hơn 1 phút, và điều phối MCP vcu-studio.
---
# vcu-director

## Luật bất di bất dịch
- **Mọi video > 1 phút**: 61–90s, mục tiêu 68–78s, ~186–252 từ thoại (lấy chính xác từ `brief.word_range`). Validator và uploader từ chối mọi thứ ngắn hơn.
- Nội dung an toàn TikTok + luật VN: chủ đề cấm (chính trị cấp cao, tôn giáo, dân tộc, quân sự/chủ quyền, thảm họa có người chết, tội phạm nghiêm trọng) bị tool chặn. Mặc định đăng `private`, có nhãn AI.

## Cấu trúc 4 lớp (tổng ~73s)
1. **Hook 0–6s** (≤10s): vào thẳng cú sốc thời sự dưới góc nhìn xóm làng.
2. **Tung hứng 6–52s**: 2–3 nhân vật đối đáp, **≥1 Easter Egg** (sổ nợ Bà Tám / sự kiện tập cũ) → `easter_eggs`.
3. **Plot Twist 52–66s**: bóc mẽ thói sĩ diện hoặc sự thật phũ phàng.
4. **Post-Credit 66–75s**: cài `new_setup` cho tập sau (kèm `new_setup_characters`).

## Vũ trụ liên kết (kiểu Marvel)
- Nếu brief có `pay_off_setup`: tập này **phải giải quyết** nó (`pays_off_setup_id`).
- Tập 12/24/36 là crossover: đủ 10 nhân vật.
- Cập nhật `debt_changes`, `status_updates`, `canon_events` để lore ghi nhớ.

## Định vị: châm biếm xã hội sâu sắc từ tin thời sự CHÍNH THỐNG
Ưu tiên hàng đầu khi lên kịch bản official:
- **Hài hước + châm biếm trào phúng kiểu *Số Đỏ* (Vũ Trọng Phụng) & *Chí Phèo* (Nam Cao):** bộc trực, cường điệu chuyện vặt thành "văn minh / tầm cỡ", nhân vật tự vả mặt ngay trong thoại, **cười và thấm ngay trong 2 giây — không ẩn ý quá sâu hay triết lý dài dòng** vì đây là video ngắn 60–80s.
- **Bám sát trend thời sự chính thống** và **bối cảnh câu chuyện đời sống trong làng Vườn Cừa**.
Châm biếm hiện tượng/thói xấu xã hội qua xóm Vườn Cừa; không bôi nhọ cá nhân, không xuyên tạc, không bịa số liệu.
Tri thức nghề nằm trong tool (`engines/satire_craft.py`) — gọi tool, đừng tự chế luật.

## Quy trình MCP
`fetch_vn_trending_news` (báo chính thống) → `analyze_news_for_satire` (chọn angle) → `plan_episode_story`
→ viết kịch bản theo `plan` + `dialogue` (điền `sources`, `fact_basis`, `action` nếu cần) → `review_script_craft`
(sửa theo `hint` tới khi ok) → `save_and_validate_script` (sửa theo `words_delta`) → `plan_shot_actions`
→ `produce_episode_video` → `commit_episode_lore` → `upload_to_tiktok`.

## Liên kết nội dung kiểu điện ảnh (người dùng yêu cầu 2026-11-29)
Điểm số của `review_script_craft` chỉ là cổng tối thiểu. Đủ checklist mà đọc như điền mẫu thì **viết lại**.

**Cấm kiểu máy móc:** nhân vật nói lần lượt theo vòng; mỗi câu một thông tin rời rạc; "Easter egg" nhét vào cho có;
twist rơi từ trên trời; cùng một phản ứng/cử chỉ lặp lại; câu thoại giải thích điều khán giả đã thấy; nhân vật nói như
đọc báo; hành động chèn vào chỉ để đổi hình.

**Cách dựng:**
- **Chuỗi nhân - quả:** nối các câu bằng "vì thế" hoặc "nhưng", không phải "rồi thì". Bỏ một câu mà truyện vẫn chạy
  nghĩa là câu đó thừa.
- **Mỗi nhân vật đang muốn một điều** trong cảnh (xù nợ, đòi nợ, chốt đơn, giữ sĩ diện). Thoại sinh ra từ cái muốn đó;
  được ngắt lời, nói lấp lửng, im lặng, đánh trống lảng.
- **Cho xem, đừng kể:** sự thật bóc ra bằng hành động/đồ vật (tờ 5 nghìn rơi ra, Bà Tám lẳng lặng mở sổ).
- **Gieo - gặt:** vật ở hậu cảnh hoặc câu nói vu vơ đầu tập quay lại thành cú twist (ghế nhựa kêu rắc → ghế gãy).
  Mô-típ mùa 1: sổ nợ, cái ghế đỏ, cái bàn trà đá (`docs/story/season1-main-arc.md`).
- **Nhịp thở:** xen câu nhanh với khoảng lặng; đặt `pause_after_sec` theo kịch tính, không đặt đều nhau.
- **`reactions`:** người đạo diễn tự viết (tiếng Anh) phản ứng của từng người nghe ở mỗi câu quan trọng, theo tâm lý
  và mâu thuẫn lúc đó. Danh sách xoay vòng trong code chỉ là phương án dự phòng.
- **`beat` (cảnh hành động 2–6s) & chuyển cảnh điện ảnh:** mỗi tập nên tận dụng bộ 5 góc máy bối cảnh có sẵn (`assets/scenes/<id>/<angle>.png`: `low_angle`, `reverse`, `side_left`, `side_right`, `medium`) để **chuyển cảnh 1–2 lần** tại các nhịp cao trào (`beat`, `twist`, `post_credit`), tránh giữ 1 khung đứng yên đơn điệu cả tập. Bố cục nhân vật phải có chiều sâu tự nhiên (tiền cảnh–trung cảnh, dáng nghiêng tương tác với đạo cụ), **không xếp hàng ngang máy móc**.
- **Nối tập:** mở tập bằng hậu quả nhìn thấy được của post-credit tập trước, không tóm tắt lại bằng lời.

**Đọc lại trước khi lưu:** Ai muốn gì? Câu nào bỏ được? Tắt tiếng thì còn hiểu chuyện đang xoay chiều ở đâu không?

## Giọng nhân vật
Cậu Vàng (chém gió kinh tế, sợ vợ) · Mèo Mướp (chốt hạ, săn sale) · Bà Tám (sổ nợ, ting-ting) · Bác Trưởng Thôn (từ hành chính, sợ đoàn kiểm tra) · Anh Ba Shiper (tin đồn từ phố) · Đen "Đất Đai" (khoe tiền đền bù) · Cu Tí (chân chất, yêu thầm Bé Na) · Thầy Hùng (thuật ngữ tiếng Anh, lỗ vì lý thuyết) · Bé Na (livestream, lộ bí mật) · Chị Dậu (nghiêm túc, âm thầm giúp Cu Tí).

## Evolution Log & Pitfalls
- Kịch bản ~198 từ ≈ 72s (xem `tests/fixtures/sample_ep01.json`). Hook >19 từ dễ vượt 10s.
- Luôn dùng `words_delta` từ lỗi `DURATION_TOO_SHORT/LONG` thay vì đoán.
- 2026-11-29: người dùng chê logic máy móc. Điểm checklist cao không đảm bảo hay; áp dụng mục "Liên kết nội dung kiểu
  điện ảnh". Biểu cảm người nghe phải được viết theo truyện (`reactions`).
- 2026-11-29: khâu lên kịch bản official ưu tiên hài hước + châm biếm trào phúng kiểu *Số Đỏ* / *Chí Phèo* (bộc trực, ăn ngay, không ẩn ý quá sâu cho video ngắn); bám trend thời sự chính thống và bối cảnh đời sống trong làng (`script_builder.py`, `satire_craft.py`).
- 2026-11-28: kỹ năng đạo diễn/biên kịch/phê bình đóng gói thành 5 MCP tool; `review_script_craft` ≥ 70 là cổng chất lượng trước khi render.
