# MASTER STORY BIBLE & HƯỚNG DẪN VẬN HÀNH AGENT (SEASON 1 – SEASON 20)

* **Dự án:** Anh Em Vườn Cừa (`anhemvuoncua` / `vcu-studio`)
* **Quy mô:** Season 1 – Season 20 (**234 tập chính thức**: 30 tập S1–S3 hiện có + **204 tập mới S4–S20** theo chuẩn 12 tập/mùa + hệ thống clip thời sự mở vô hạn từ Season 21+)
* **Tốc độ sản xuất & phát hành:** 2–3 tập/tuần (~4–6 tuần/season; hoàn thành 20 season trong khoảng 1,5 – 2,3 năm)
* **Mục đích tài liệu:** Bộ nhớ cốt lõi (System Knowledge Base) cho AI Agent tự động lên ý tưởng, viết kịch bản `EpisodeScript` (`script.json`), xuất prompt tạo hình 3D/video và chuẩn hóa lời thoại TTS.

---

## PHẦN 1: 7 QUY TẮC CỐT LÕI CHO AI AGENT (AGENT SYSTEM RULES)

1. **Bản sắc "Làng trong Phố":** Mọi chủ đề vĩ mô (quy hoạch, sáp nhập, tài chính quốc tế, AI, Net Zero, tinh gọn bộ máy) đều phải được kéo về lăng kính bình dị của **Làng Vườn Cừa** — ốc đảo thôn quê xứ Quảng nằm lọt giữa lòng siêu đô thị mới.
2. **Chất văn học trào phúng & Khẩu khí địa phương:**
   * Thủ pháp **đối lập thanh – tục** kiểu *Vũ Trọng Phụng (Số Đỏ)*, *Nam Cao (Chí Phèo)*, *Tú Xương*: đặt ngôn từ trang trọng, vĩ mô vào miệng chó mèo bàn chuyện vặt rồi tự vả mặt ngay trong câu sau.
   * Xen kẽ tự nhiên **≥ 6 từ Quảng Nam/tập** (`răng, rứa, mô, tê, ni, chừ, hỉ, nghen, mần, chi, ngó, trốc, mệ, ri`) cùng cảm thán đời thường hài hước nhẹ (*bà nội cha nó, bố khỉ, khỉ gió, chết tiệt, đồ quỷ sứ, điên máu, cha nội, cái đồ trời đánh*) đúng điểm nổ cảm xúc.
3. **Cấu trúc chuẩn video ngắn > 1 phút (`61s – 90s`, mục tiêu `76s – 82s`):**
   * **Hook (0s – 5s, ≤ 18 từ):** Vào thẳng cao trào tranh cãi hoặc nghịch lý châm biếm.
   * **Banter & Beat (5s – 55s):** Tối đa **4 nhân vật/cảnh**, đối đáp nhanh, chuyển góc máy `angle` / `beat.angle` (`low_angle`, `reverse`, `side_left`, `side_right`, `medium`), diễn xuất đứng/ngồi/di chuyển dùng đạo cụ (`v1.2.0`).
   * **Twist & Chốt thơ (55s – 75s):** Lật kèo bằng hành động/đạo cụ + **2–4 câu thơ lục bát hoặc thất ngôn trào phúng** làm điểm neo đạo lý.
   * **Post-Credit:** Cài `new_setup` móc nối thẳng sang tập tiếp theo.
4. **Cấu trúc 12 Tập / Season (Tỷ lệ vàng 8 Main Arc + 4 Topical Filler — từ Season 4 trở đi):**
   * **8 tập Mạch Chính (`MAIN_ARC` — Tập 1, 2, 3, 5, 6, 8, 9, 11, 12 trong mùa; riêng 1 tập trong chuỗi 1, 2, 3, 5, 6, 8, 9, 11, 12 có thể xoay nhẹ làm cầu nối):** Đẩy diễn biến dài hơi (Mở màn → Triển khai → Xung đột → Biến cố → Cao trào → Kết mở).
   * **3–4 tập Thời Sự Độc Lập (`TOPICAL_FILLER` — Tập 4, 7, 10 trong mỗi mùa):** Đứng độc lập hoàn toàn tại Quán trà đá đầu ngõ (`quan_tra_da_dau_ngo`) hoặc Sân đình làng (`san_dinh_lang`) để bình luận sự kiện nóng ngoài đời thực trong tuần mà không làm đứt mạch chính.
5. **Quy tắc Phi Thời Gian (Timeless Rule — CẤM mốc năm cụ thể):**
   * **Tuyệt đối không dùng mốc năm dương lịch** (`2025, 2026, 2030, 2045...`) trong tiêu đề hoặc lời thoại nhân vật.
   * Thay bằng ẩn dụ hành chính trường tồn: *"Kỷ Nguyên Mới"*, *"Đề Án Tầm Nhìn Thập Kỷ"*, *"Quy Hoạch Vươn Tầm"*, *"Ngày Làng Lên Phố Lớn"*.
6. **Quy tắc An Toàn Pháp Lý & Nền Tảng (BẮT BUỘC):**
   * Tuyệt đối **0 từ khóa `FORBIDDEN`** (`src/vcu_studio/engines/satire_craft.py`); không nêu tên cá nhân, lãnh đạo, doanh nghiệp, vụ án thật hoặc cơ quan nhà nước nguyên văn — luôn dùng **danh xưng ẩn dụ động vật**.
   * Không phê phán chủ trương lớn; chỉ châm biếm **cách thực thi méo mó ở cơ sở** (bệnh thành tích, quan liêu, nhóm lợi ích, tâm lý khôn lỏi/sính ngoại).
   * Phụ đề đẩy lên Safe Zone (1/3 dưới, chừa lề phải); bật nhãn AI (`is_aigc: true`).
7. **Quy tắc Kết Mở Vĩnh Cửu (Perpetual Sitcom):**
   * Không bao giờ tiêu diệt hay xóa sổ vĩnh viễn các nhân vật trụ cột (Cậu Vũ và dàn dân làng).
   * Tuyến quan chức dùng cơ chế **"luân chuyển cán bộ"** để thay đổi hoặc tái xuất qua các mùa. Sau Season 20 mở khóa vô hạn sang **Season 21+**.

---

## PHẦN 2: CẦU NỐI MIX TỪ SEASON 1–3 HIỆN CÓ SANG SEASON 4–20

### 2.1. Hiện trạng Canon đã hoàn thành (30 tập trên nhánh `stories`)
* **Season 1 (`ep_001` – `ep_010`, 10 tập):** *Cái bàn trà đá đầu ngõ* — Thiết lập 10 nhân vật gốc, Sổ nợ Bà Tám (Cậu Vàng tất toán 15k ở Tập 10), chiếc ghế nhựa đỏ gãy được Cu Tí hàn thép, cặp đôi Cu Tí – Bé Na, Đen "Đất Đai" mất trắng cọc dự án ma và hoàn lương phụ xưởng Cu Tí.
* **Season 2 (`ep_011` – `ep_020`, 10 tập):** *Phố Biển Trong Mơ & Mùa Lũ Vườn Cừa* — Cơn sốt "lên phố" giai đoạn tin đồn/thử nghiệm đổi địa chỉ sáp nhập và mùa mưa lũ Tam Kỳ gắn kết tình xóm làng.
* **Season 3 (`ep_021` – `ep_030`, 10 tập):** *Kỷ Nguyên AI, Review Bẩn & Cú Lật Mặt Xóm Trên* — Bóc trần AI giả mặt, karaoke loa kẹo kéo, cò mồi vàng, review bẩn; 5 tập mở rộng xử lý làn sóng du lịch, homestay phông bạt, tour đặt cọc ảo, quỹ cộng đồng và chiếc xe đen bí ẩn. **Post-Credit `ep_030`:** Đoàn khách và một gia đình từ Phố Biển chuẩn bị tới Vườn Cừa, mở tuyến người cũ trở về.

### 2.2. Mạch Mix mượt mà sang Season 4 (`ep_031`)
* **Nối thẳng Post-Credit `ep_030`:** Nhờ clip viral cuối Mùa 3, Vườn Cừa trở thành điểm nóng trên mạng. Đúng lúc Cậu Vàng tự phong hướng dẫn viên đón khách, **Gia đình nhập cư (Anh Tám Còi – Chị Bảy Lanh – Bé Bi)** từ Phố Biển vỡ nợ lướt sóng đất dạt về thuê nhà trọ cuối hẻm (`nha_tro_tam_bay`), CÙNG LÚC **Vũ Mèo Rừng ("Cậu Vũ")** — người con gốc Vườn Cừa thành đạt trên Phố Biển — đánh xe sang hồi hương với danh nghĩa *"tài trợ chỉnh trang cổng làng đón khách du lịch sinh thái"*.
* **Ba sợi chỉ gốc tiếp tục sống xuyên suốt S4–S20:**
  1. **Sổ nợ Bà Tám** (Big Data xóm làng — đối trọng với mọi báo cáo tài chính/sổ sách của quan chức & Cậu Vũ).
  2. **Chiếc ghế nhựa đỏ hàn thép của Cậu Vàng** (vẫn kêu rắc mỗi khi chém gió quá đà, biểu tượng của sự thật thà trước cơn bão đô thị hóa).
  3. **Cu Tí – Bé Na – Đen "Đất Đai"** (Cu Tí & Bé Na giữ lửa làm ăn tử tế; Đen luôn bị Cậu Vũ và các cơn sóng làm giàu cám dỗ rồi lại phải tỉnh ngộ).
* **Phân tách S2 vs S14:** S2 chỉ là giai đoạn *rục rịch tin đồn đổi tên địa chỉ*, còn **S14** là mốc lịch sử *chính thức hợp nhất địa giới Phố Biển – Nam Sông*, Làng Vườn Cừa chính thức mang hộ khẩu Phường thuộc Siêu Đô Thị.

---

## PHẦN 3: BẢNG TỔNG QUAN 20 SEASON (234 TẬP)

| Giai đoạn | Season | Tập | Tên Mùa | Trọng tâm & Bước ngoặt |
| :---: | :---: | :---: | :--- | :--- |
| **GĐ 1** | **S1** | `001–010` | Cái Bàn Trà Đá Đầu Ngõ *(đã có)* | 10 nhân vật gốc, Sổ nợ Bà Tám, Ghế nhựa đỏ, Đại hội Họp Xóm |
| **GĐ 1** | **S2** | `011–020` | Phố Biển Trong Mơ & Mùa Lũ *(đã có)* | Tin đồn lên phố, đổi địa chỉ, mùa mưa lũ Tam Kỳ |
| **GĐ 1** | **S3** | `021–030` | Lật Mặt Xóm Trên *(đã có)* | AI giả mặt, karaoke, vàng giả, review bẩn → Clip viral kéo khách về làng |
| **GĐ 2** | **S4** | `031–042` | Hàng Xóm Mới & "Cậu Vũ" Hồi Hương | Nhà Tám Còi–Bảy Lanh–Bé Bi về trọ; Cậu Vũ hồi hương tài trợ cổng làng |
| **GĐ 2** | **S5** | `043–054` | Bàn Tiệc Ngoại Giao & Dây Tơ Rễ Má | Phòng VIP Hương Biển & 7 Quan chức Phố Biển; văn hóa phong bì & nói nước đôi |
| **GĐ 2** | **S6** | `055–066` | Quả Bóng Thông Tin & Cuộc Tuyển Quân | Đài Loa Phường úp mở siêu dự án; Vũ lập đội cò đất; Cậu Ấm Poodle xuất hiện |
| **GĐ 3** | **S7** | `067–078` | Địa Chấn Đường Sắt Cao Tốc | Bản đồ ga tàu cao tốc rò rỉ; Sàn BĐS Gốc Đa; vest + dép tổ ong gọi Chủ tịch |
| **GĐ 3** | **S8** | `079–090` | Vòng Xoáy Dây Tơ & Cạm Bẫy COCC | Cắm sổ đỏ qua Cậu Ấm Poodle; ngâm hồ sơ, đất trùng chủ, tình làng rạn nứt |
| **GĐ 3** | **S9** | `091–102` | Đóng Băng & Đổi Ván Bài | Thanh tra rà soát; Vũ rút chân & khoanh nợ tạo món nợ ân tình; *"bán giấc mơ"* |
| **GĐ 4** | **S10** | `103–114` | Khởi Nghiệp Ảo & Du Lịch "Chữa Lành" | Lùa gà khóa học làm giàu, tiền ảo, thủ tục "trên trải thảm dưới rải đinh" |
| **GĐ 4** | **S11** | `115–126` | Cuộc Chiến Vỉa Hè & Cán Bộ Cải Cách | Cán Bộ Trẻ Khỉ Kính Cận áp quy định ngoại nhập đụng độ nếp sống lão làng |
| **GĐ 4** | **S12** | `127–138` | Đế Chế Truyền Thông & Quyền Lực Mềm | Vũ bắt tay Bà Công Đỏ tẩy trắng; drama sao kê & "xin lỗi bằng văn bản" |
| **GĐ 4** | **S13** | `139–150` | Thế Hệ Kế Cận: Chạy Trường & Chạy Ghế | Bé Bi vào mùa thi; hội phụ huynh, lạm phát bằng cấp, suất ngoại giao Ông Cú Mèo |
| **GĐ 4** | **S14** | `151–162` | Hộ Khẩu Thành Phố, Tâm Hồn Thôn Quê | Hợp nhất địa giới Phố Biển – Nam Sông; thành Phường Siêu Đô Thị dù hẻm ngập |
| **GĐ 5** | **S15** | `163–174` | Cơn Lốc Tinh Gọn & Ghế Ít Mông Nhiều | Chính quyền 2 cấp; quan chức viết đề án giữ ghế; Vũ gom cựu sếp làm cố vấn |
| **GĐ 5** | **S16** | `175–186` | Bão Chuyển Đổi Số & Chữ Ký Điện Tử | Sáo Máy 4.0, mã OTP, cò bấm app hộ, Sàn dữ liệu vườn cau |
| **GĐ 5** | **S17** | `187–198` | Giấc Mộng Thu Nhập Cao & Áp Lực 2 Con Số | Giao KPI tăng trưởng 2 con số về quán trà đá; làm đẹp báo cáo con gà buồng cau |
| **GĐ 5** | **S18** | `199–210` | Trung Tâm Tài Chính & Khu Thương Mại Tự Do | Mr. Mèo Anh "Việt Kiều"; Quỹ đầu tư Vườn Cừa, phái sinh, tài sản số, sandbox |
| **GĐ 5** | **S19** | `211–222` | Chuyển Đổi Xanh & Thuế Khí Thải Chuồng Trại | Chuyên Viên Ếch Xanh đo carbon bếp củi; Vũ gom tín chỉ xanh bán tẩy xanh |
| **GĐ 5** | **S20** | `223–234` | Vườn Cừa Giữa Kỷ Nguyên Mới | Tàu cao tốc chạy thử; đối thoại 3 thế hệ tại quán trà đá → **Kết mở S21+** |

---

## PHẦN 4: BẢNG ÁNH XẠ 16 NHÂN VẬT MỚI & 12 BỐI CẢNH MỚI (`data/world_bible.json`)

Toàn bộ đã được đăng ký sẵn trong `data/world_bible.json` (sẵn sàng cho lệnh `vcu assets generate` sau khi Tập 2 hoàn thành):

### 4.1. 16 Nhân vật mới (tổng 26 nhân vật)
* **Nhóm Nhập cư (`nhap_cu`, S4+):** `tam_coi` (`CHAR_IMM_01`), `bay_lanh` (`CHAR_IMM_02`), `be_bi` (`CHAR_IMM_03`).
* **Nhóm Doanh nhân (`doanh_nhan`, S4+ / S18+):** `cau_vu` (`CHAR_BIZ_01`), `mr_meo_anh` (`CHAR_FIN_01`).
* **Nhóm Quan chức Phố Biển (`quan_chuc`, S5+):** `ong_cao_quy_hoach` (`CHAR_OFF_01`), `ong_trau_mong` (`CHAR_OFF_02`), `ong_tac_ke` (`CHAR_OFF_03`), `ong_bec_gie_nghiem` (`CHAR_OFF_04`), `cu_ho_gia` (`CHAR_OFF_05`), `ba_cong_do` (`CHAR_OFF_06`), `ong_cu_meo` (`CHAR_OFF_07`).
* **Nhóm COCC (`cocc`, S6+ / S11+):** `cau_am_poodle` (`CHAR_COCC_01`), `khi_kinh_can` (`CHAR_COCC_02`).
* **Nhóm Kỷ nguyên mới (`ky_nguyen_moi`, S16+ / S19+):** `sao_may_40` (`CHAR_AI_01`), `ech_xanh_carbon` (`CHAR_ECO_01`).

### 4.2. 12 Bối cảnh mở rộng (tổng 26 bối cảnh)
`biet_phu_cau_vu` (`SC_08`), `nha_tro_tam_bay` (`SC_09`), `phong_vip_huong_bien` (`SC_10`), `khu_hanh_chinh_do_thi` (`SC_11`), `dai_loa_phuong` (`SC_12`), `san_bds_goc_da` (`SC_13`), `bai_dat_phan_lo_tam_ky` (`SC_14`), `hoi_truong_toa_dam` (`SC_15`), `phong_hop_tinh_gon` (`SC_16`), `tram_hanh_chinh_so` (`SC_17`), `trung_tam_tai_chinh` (`SC_18`), `tram_carbon_vuon_cau` (`SC_19`).
