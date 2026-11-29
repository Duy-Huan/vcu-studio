# HƯỚNG DẪN PHÁT TRIỂN MỞ RỘNG PHASE 2: KỶ NGUYÊN ĐÀO SÂU NHÂN VẬT (SEASON 21 – 25 & MODULAR S26+)

* **Dự án:** Anh Em Vườn Cừa (`anhemvuoncua` / `vcu-studio`) — Phát triển tập trung trên **1 Kênh TikTok Duy Nhất**.
* **Mô hình:** Vũ trụ Kể chuyện Đa tuyến (*Character-Driven Seasons* S21–S24 → *Đại Sự Kiện Crossover* S25 → *Modular Topical Seasons* từ S26+ trở đi).
* **Chốt kho Asset 2 Phase (S1–S25):** Toàn bộ **34 nhân vật** (10 gốc + 16 Phase 1 + 8 Phase 2) và **34 bối cảnh** (14 gốc + 12 Phase 1 + 8 Phase 2) được đăng ký cố định trong `data/world_bible.json`, sẵn sàng generate ngay sau khi Tập 2 hoàn thành để release chốt bản codebase tuyến truyện.
* **Cơ chế từ Season 25+ / Season 26+ trở đi:** Mỗi mùa là một **chủ đề thời sự chuyên sâu** (Y tế, Showbiz/Giải trí, Giáo dục số, Giao thông xanh...); nhân vật khách mời (`Guest Protagonist`) và bối cảnh đặc thù sẽ được generate riêng cho mùa đó hoặc tận dụng lại kho 34 nhân vật & 34 bối cảnh cốt lõi.

---

## PHẦN 1: 5 QUY TẮC VẬN HÀNH PHASE 2 CHO AI AGENT

1. **Cấu trúc Mùa Chuyên Sâu (Character-Driven Season – 12 Tập/Mùa):**
   * Mỗi Season (12 tập) chọn **1 hoặc 1 cặp nhân vật làm Trung Tâm (`protagonist`)** để đào sâu quá khứ, nội tâm, mánh khóe hoặc góc khuất xã hội.
   * **Tỷ lệ vàng 8 + 4 bất biến:** 8–9 tập `MAIN_ARC` chạy mạch truyện riêng của nhân vật trung tâm + 3–4 tập `TOPICAL_FILLER` (Tập 4, 7, 10 trong mùa) bắt trend thời sự độc lập.
2. **Điểm Tụ Quán Trà Đá (`quan_tra_da_dau_ngo` — The Village Hub Rule):**
   * Dù bối cảnh chính của mùa mở rộng ra công trường, chung cư cao cấp, phòng thanh tra hay trung tâm dữ liệu ngầm, **mỗi tập bắt buộc có điểm tụ về Quán Trà Đá Vườn Cừa** (hoặc lời bình/câu thơ chốt của dân làng gốc: Cậu Vàng, Bà Tám, Mèo Mướp, Thầy Hùng) để giữ hồn cốt *Làng trong Phố*.
3. **Sợi Dây Liên Kết Ngầm (Cross-Season Domino Effect):**
   * Quyết định của nhân vật chính cuối mùa trước tạo ra biến cố mở màn cho mùa sau:
     - **S21 (Hồ Sơ Cậu Vũ)** → Lộ đầu mối sổ sách giao dịch cũ → kích hoạt **S22 (Đoàn Thanh Tra Bà Chó Săn)**.
     - **S22 (Góc Khuất Phòng Họp)** → Siết dự án & sa thải/tái cơ cấu khu công nghiệp → công nhân dạt về xóm trọ mở màn **S23 (Nhật Ký Xóm Trọ)**.
     - **S23 (Nhật Ký Xóm Trọ)** → Bé Bi chứng kiến tín dụng đen & quảng cáo láo bủa vây xóm trọ → lập kênh review Gen Alpha mở màn **S24 (Lăng Kính Thế Hệ Mới)**.
     - **S24 (Lăng Kính Thế Hệ Mới)** → Clip bóc phốt thuật toán đô thị viral làm Sáo Máy 4.0 kích hoạt chế độ "bảo tàng sống không internet" → bùng nổ **S25 (Đại Sự Kiện Crossover: Cơn Bão Thuật Toán & Đại Hội Làng)**.
4. **Chu kỳ Crossover & Modular từ Season 25+:**
   * **Season 25:** Đại sự kiện Crossover gom toàn bộ dàn nhân vật Phase 1 + Phase 2.
   * **Season 26+ (Vô hạn):** Mỗi mùa chọn 1 chủ đề thời sự lớn + 1–2 `Guest Protagonist` (ví dụ: S26 *Bác Sĩ Cò Trắng* — y tế & thần dược; S27 *Đạo Diễn Khỉ Đột* — showbiz & từ thiện làm màu), generate asset riêng cho mùa đó hoặc tái sử dụng kho 34×34 của 2 Phase.
5. **Quy tắc Phi Thời Gian & An Toàn Pháp Lý:**
   * Tuyệt đối không dùng mốc năm dương lịch (`2025`–`2050`), 0 từ `FORBIDDEN`, chỉ dùng danh xưng ẩn dụ động vật, chốt thơ lục bát / thất ngôn trào phúng.

---

## PHẦN 2: ÁNH XẠ 8 NHÂN VẬT & 8 BỐI CẢNH PHASE 2 (`data/world_bible.json`)

### 2.1. 8 Nhân vật cốt lõi Phase 2 (S21 – S25)
| Mã Bible | `id` trong `vcu-studio` | Nhân vật | Loài | Nhóm | Mùa ra mắt |
| :--- | :--- | :--- | :--- | :--- | :---: |
| `CHAR_P2_01` | `lao_hac_den` | Lão Hạc Đen | Chim Hạc cổ trụi lông | `doanh_nhan` | S21 |
| `CHAR_P2_02` | `thu_ky_meo_xiem` | Cô Thư Ký Mèo Xiêm | Mèo Xiêm mắt xanh | `doanh_nhan` | S21 |
| `CHAR_P2_03` | `ba_thanh_tra_cho_san` | Bà Thanh Tra Chó Săn | Chó Săn Bloodhound | `thanh_tra` | S22 |
| `CHAR_P2_04` | `chuyen_vien_lua` | Anh Chuyên Viên Lừa | Chú Lừa nhỏ con | `quan_chuc` | S22 |
| `CHAR_P2_05` | `chuot_tui_cong_nhan` | Chú Chuột Túi Công Nhân | Chuột túi (Kangaroo) | `lao_dong` | S23 |
| `CHAR_P2_06` | `bo_cap_tin_dung` | Gã Bò Cạp Tín Dụng | Bò cạp | `tin_dung_den` | S23 |
| `CHAR_P2_07` | `meo_munchkin` | Cô Bé Mèo Munchkin | Mèo chân ngắn Munchkin | `the_he_moi` | S24 |
| `CHAR_P2_08` | `tien_si_bach_tuoc` | Tiến Sĩ Bạch Tuộc | Bạch tuộc | `ky_nguyen_moi` | S25 |

*(Lưu ý: Từ **Season 26+**, các khách mời thời sự như `bac_si_co_trang` / `CHAR_P2_09`, `dao_dien_khi_dot` / `CHAR_P2_10` sẽ được đăng ký & generate riêng theo từng mùa thời sự cụ thể.)*

### 2.2. 8 Bối cảnh mở rộng Phase 2 (`SC_20` – `SC_27`)
| Mã cảnh | `location_id` | Tên bối cảnh | Dùng cho Season |
| :--- | :--- | :--- | :---: |
| `SC_20` | `quan_com_chi_bay` | Quán Cơm Bình Dân Chị Bảy | S23+ |
| `SC_21` | `day_tro_cong_nhan` | Dãy Trọ Công Nhân Ngõ Sâu | S23+ |
| `SC_22` | `phong_thanh_tra_kin` | Phòng Hỏi Cung / Thanh Tra Kín | S22, S25 |
| `SC_23` | `sanh_chung_cu_cao_cap` | Sảnh Chung Cư Cao Cấp Sát Vách Làng | S24+ |
| `SC_24` | `cong_truong_chuyen` | Cổng Trường Chuyên Siêu Đô Thị | S13, S24 |
| `SC_25` | `trung_tam_du_lieu_ngam` | Trung Tâm Dữ Liệu Ngầm (Server Room) | S25 |
| `SC_26` | `tiem_cam_do_vay_nhanh` | Tiệm Cầm Đồ & Tài Chính Nhanh | S23+ |
| `SC_27` | `ca_phe_san_thuong` | Quán Cà Phê Sân Thượng View Toàn Cảnh | S21+ |
