# HƯỚNG DẪN PHÁT TRIỂN MỞ RỘNG PHASE 3 & PHASE 4: VƯƠNG TRIỀU HỒNG LƯ & ĐẠI CHIẾN ĐỊA BÀN (SEASON 27 – SEASON 35)

* **Dự án:** Anh Em Vườn Cừa (`anhemvuoncua` / `vcu-studio`) — Phát triển tập trung trên **1 Kênh TikTok Duy Nhất**.
* **Cấu trúc mở rộng:** 1 mùa cầu nối thời sự (**Season 26**: *Phòng Khám Vẽ Bệnh & Thần Dược*) + **9 Season Phase 3 & 4** (**Season 27 – Season 35**, 108 tập, chuẩn **12 tập/season** theo tỷ lệ vàng 8 Mạch Chính + 4 Thời Sự Độc Lập).
* **Trục xung đột trung tâm:** Phe **Khối phố Hương Trà – Làng Vườn Cừa** (*Quyền lực mềm*: tư bản quan hệ, tài chính, công nghệ của Cậu Vũ) đối đầu trực diện với Phe **Khối phố Hồng Lư** (*Quyền lực cứng*: tư bản bến bãi, luật ngầm gia tộc, cơ bắp của Ông Quân – Cậu Hải thuộc Tập đoàn Quân Thị).
* **Chốt kho Asset 4 Phase (S1 – S35):** Toàn bộ **40 nhân vật** (10 gốc + 16 Phase 1 + 8 Phase 2 + 6 Phase 3–4) và **39 bối cảnh** (14 gốc + 12 Phase 1 + 8 Phase 2 + 5 Phase 3–4) đã được gom đầy đủ trong `data/world_bible.json` để render chung **1 đợt ngay sau khi Tập 2 hoàn thành**.

---

## PHẦN 1: 6 QUY TẮC VẬN HÀNH PHASE 3 & PHASE 4

1. **Hài Đen Tối & Ẩn Dụ "Giang Hồ Hoàn Lương" (100% An Toàn TikTok):**
   * Tuyệt đối **không cổ xúy bạo lực, máu me hay hành vi vi phạm pháp luật**; 0 từ khóa `FORBIDDEN`.
   * Châm biếm sự lố bịch của việc *"tập đoàn hóa luật rừng"*: phe Hồng Lư mặc vest sang trọng, họp hội đồng quản trị nghiêm túc, nói đạo lý gia tộc thâm trầm nhưng thực chất lại tranh từng mét vỉa hè, bãi cát, bến xe hay tiệm cầm đồ.
2. **Đối Lập Hai Loại Quyền Lực (Hương Trà vs. Hồng Lư):**
   * **Hương Trà – Vườn Cừa (`cau_vu`):** Đi cửa sau hành chính, dùng thuật ngữ tài chính/công nghệ, lách luật bằng quy trình và truyền thông.
   * **Hồng Lư (`ong_quan`, `cau_hai`, `lao_luong`):** Giải quyết tranh chấp bằng "luật ngầm", uy tín gia tộc, đe dọa tâm lý và chi phối dòng tiền mặt trực tiếp.
3. **Điểm Tụ Quán Trà Đá (`quan_tra_da_dau_ngo`):**
   * Mỗi tập bắt buộc có ít nhất 1 phân cảnh hoặc 5–8 giây kết tập quay về Quán Trà Đá đầu ngõ để dân làng gốc bình luận, làm 2–4 câu thơ lục bát/thất ngôn trào phúng chốt hạ.
4. **Cấu trúc 12 Tập / Season (8 Main Arc + 4 Topical Filler):**
   * Tập 4, 7, 10 trong mỗi mùa là tập thời sự độc lập bắt trend nóng ngoài đời thực.
5. **Quy tắc Phi Thời Gian (Timeless Rule):** Không dùng mốc năm dương lịch cụ thể trong thoại hoặc tiêu đề.
6. **Bản Địa Hóa & An Toàn Pháp Lý:** Dùng địa danh văn hóa Tam Kỳ (*Khối phố Hương Trà*, *Khối phố Hồng Lư*, *Sông Tam Kỳ*) kết hợp nhân vật động vật nhân hóa; không gán ghép cá nhân/tổ chức có thật.

---

## PHẦN 2: ÁNH XẠ 6 NHÂN VẬT & 5 BỐI CẢNH PHASE 3–4 (`data/world_bible.json`)

### 2.1. 6 Nhân vật mới Phe Hồng Lư (tổng kho 4 Phase = 40 nhân vật)
| Mã Bible | `id` trong `vcu-studio` | Nhân vật | Loài | Vai trò | Mùa ra mắt |
| :--- | :--- | :--- | :--- | :--- | :---: |
| `CHAR_P3_01` | `ong_quan` | Ông Quân ("Người Phán Xử Hồng Lư") | Chó Ngao Tây Tạng xám bạc | Chủ tịch Tập đoàn Quân Thị | S27 |
| `CHAR_P3_02` | `cau_hai` | Cậu Hải | Chó Doberman trẻ | Phó TGĐ Bến bãi & Tài chính nhanh | S27 |
| `CHAR_P3_03` | `lao_luong` | Lão Lương ("Quân Sư Quân Thị") | Mèo Xiêm già gầy | Phó Chủ tịch, cố vấn pháp lý/tài chính | S27 |
| `CHAR_P3_04A` | `bao_ngao` | Bảo "Ngáo" | Chó Phú Quốc tai vểnh | Đệ tử ruột Cậu Hải (nghiện TikTok) | S27 |
| `CHAR_P3_04B` | `tuan_seo` | Tuấn "Sẹo" | Mèo Mướp to xác | Đệ tử ruột Cậu Hải (chuyên lỡ lời) | S27 |
| `CHAR_P3_05` | `ba_lan` | Bà Lan ("Phu Nhân Tập Đoàn") | Mèo Ba Tư trắng quý phái | Vợ Ông Quân, chủ Quỹ Từ Thiện Tâm An | S27 |

### 2.2. 5 Bối cảnh mở rộng Phase 3–4 (tổng kho 4 Phase = 39 bối cảnh)
| Mã cảnh | `location_id` | Tên bối cảnh | Dùng cho Season |
| :--- | :--- | :--- | :---: |
| `SC_28` | `biet_phu_hong_lu` | Biệt Phủ Hồng Lư (Phòng Phán Xử) | S27+ |
| `SC_29` | `ben_cat_ven_song` | Bến Cát & Bãi Vật Liệu Ven Sông Tam Kỳ | S27+ |
| `SC_30` | `tiem_cam_do_quan_thi` | Tiệm Cầm Đồ "Quân Thị 24/7" | S29, S33+ |
| `SC_31` | `cau_noi_huong_tra_hong_lu` | Cây Cầu Nối Hương Trà – Hồng Lư | S30, S34+ |
| `SC_32` | `san_khau_tu_thien_lang_tren` | Sân Khấu Từ Thiện & Hội Chợ Làng Trên | S27, S32+ |
