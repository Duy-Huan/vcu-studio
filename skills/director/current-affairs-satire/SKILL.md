---
name: current-affairs-satire
description: Quy trình chuyển hóa tin thời sự chính thống & hot trend TikTok thành kịch bản châm biếm đời sống làng Vườn Cừa — đúng sự thật gốc, lên án thói xấu xã hội sắc bén, 100% an toàn luật VN và TikTok.
---
# current-affairs-satire

## 1. Quy trình 4 bước từ tin nóng → kịch bản 100/100 craft
1. **Lọc nguồn chính thống:** chạy `fetch_vn_trending_news` (VnExpress, Tuổi Trẻ, Thanh Niên, VietnamPlus, Nhân Dân, VTV) — tuyệt đối không lấy tin đồn vô căn cứ.
2. **Bóc nghịch lý xã hội:** chạy `analyze_news_for_satire` để tách sự kiện thành *hiện tượng xã hội* (vd: vàng ế vẫn chênh giá → tâm lý thổi giá & lùa gà; sáp nhập địa danh → sĩ diện "lên phố" & rối địa chỉ; AI bùng nổ → deepfake bán hàng dỏm; karaoke ồn → núp bóng "chữa lành").
3. **Neo sự thật gốc (`sources` + `fact_basis`):** giữ đúng 1–2 con số/mốc sự kiện thật từ bài báo gốc trong `fact_basis` và gắn URL vào `sources`. **Không bao giờ bịa thêm số liệu báo chí** — mọi chi tiết phóng đại hài hước phải rõ là chuyện hư cấu trong xóm Vườn Cừa.
4. **Đưa vào đời sống làng (10 nhân vật, 14 bối cảnh):** chọn tối đa 4 nhân vật có lợi ích đối chọi nhau tại bối cảnh phù hợp nhất (`quan_nhau_ven_song`, `quan_karaoke_xom`, `quan_mi_quang_com_ga`, `tap_hoa_ba_tam`, `cho_sang_huong_tra`, `san_dinh_lang`…).

## 2. Chốt an toàn nội dung (Luật VN + Chính sách TikTok)
- **Chặn tuyệt đối:** chính trị cấp cao, tôn giáo, phân biệt vùng miền/dân tộc, quân sự/chủ quyền, thảm họa có thương vong/người chết, công kích cá nhân/doanh nghiệp thật có tên cụ thể.
- **Vùng xanh sắc bén:** thói sĩ diện, phông bạt, FOMO đầu tư ảo, lừa đảo góp vốn, review bẩn ăn tiền booking, AI giả mặt bán hàng dỏm, bệnh thành tích, họp hành thủ tục rườm rà, ô nhiễm tiếng ồn karaoke, tình làng nghĩa xóm vượt mưa lũ.
- Luôn chạy `review_script_craft` (yêu cầu ≥ 70, `forbidden: []`) và `save_and_validate_script` (61–90s) trước khi render.

## Evolution Log & Pitfalls
- 2026-11-29: Khởi tạo skill chuẩn hóa quy trình chắt lọc tin thời sự & trend TikTok cho Mùa 3 trở đi.
